"""Replaying an earlier walk's moves instead of deciding them again.

A journey that was already walked has a recipe: on this kind of screen, press that
control; type these words there; scroll down. A walk made later to see the same journey
another way (in dark mode, with the largest text, in another language) does not need the
model to work the route out again. It follows the recipe, and the model is asked only
where the app no longer matches it.

One move is replayed only when both hold:

- the screen in front is the same kind of screen the move was made on (its structure,
  never its words: `journey.screen.kind_of`)
- the control the move used can be found again without its words (its id, or where it
  sits: `journey.safety.known.identity`), at the same place among its like

Otherwise the replayer says nothing and the model decides that move as in any walk; the
replay picks up again as soon as the screen matches the recipe's current or next move.

A replayed move is an ordinary move. It is handed to the executor like one the model
chose, so the guard checks it before it reaches the phone, and it is recorded the same
way. When every move of the recipe was replayed and reached the phone, and the screen is
the kind the earlier walk ended on, the journey is called completed, which starts the
second look as for any walk: replaying never decides that a journey worked, it only gets
there. If the model had to make even one move, or one replayed move did not reach the
phone, the replayer does not say how the journey ended: the model does, from what it
sees.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from journey.explore.turn import Action, ActionType, JourneyState, Turn
from journey.safety.known import identity, receiver
from journey.screen import Element, Observation, kind_of

REPLAYED = "replayed from the light walk"
PRESSES = (ActionType.TAP, ActionType.LONG_PRESS, ActionType.TYPE)
REPLAYABLE = (*PRESSES, ActionType.SCROLL, ActionType.BACK)


@dataclass(frozen=True, slots=True)
class Recorded:
    """One move of an earlier walk."""

    screen: Observation          # the screen it was made on
    name: str                    # what that screen was called
    kind: str                    # tap, long_press, type, scroll, back
    target: int = -1             # the element that was used, in `screen`
    text: str = ""               # for type
    submit: bool = False         # for type: Enter was pressed after
    direction: str = ""          # for scroll


@dataclass(frozen=True, slots=True)
class Script:
    """An earlier walk of one journey, as a recipe."""

    moves: tuple[Recorded, ...]
    end: Observation | None = None       # the screen the earlier walk ended on
    end_name: str = ""
    outcome: str = ""                    # how it ended, in words


def usable(move: Recorded) -> bool:
    """A recorded move that can be made again as it was."""
    try:
        kind = ActionType(move.kind)
    except ValueError:
        return False
    if kind not in REPLAYABLE:
        return False
    return kind is not ActionType.TYPE or bool(move.text)


class Replayer:
    """Hands out the next move of each journey's recipe, when the screen matches it."""

    def __init__(self, scripts: Mapping[str, Script]) -> None:
        self._scripts = scripts
        self._at: dict[str, int] = {}            # the next move of each journey's recipe
        self._handed: set[str] = set()           # the model made the last move
        self._model_once: set[str] = set()       # a replayed move missed: the model's turn
        self._off_recipe: set[str] = set()       # the recipe alone did not make this walk
        self.replayed = 0

    def begin(self, journey_id: str) -> None:
        """A walk of `journey_id` starts (again): its recipe starts from the top."""
        self._at.pop(journey_id, None)
        for held in (self._handed, self._model_once, self._off_recipe):
            held.discard(journey_id)

    def next(self, journey_id: str, obs: Observation) -> Turn | None:
        """The next move for `journey_id` on the screen `obs`, or None when the model
        must decide it."""
        script = self._scripts.get(journey_id)
        if script is None:
            return None
        if journey_id in self._model_once:
            self._model_once.discard(journey_id)
            self._model(journey_id)
            return None
        at = self._at.get(journey_id, 0)
        kind = kind_of(obs.elements)
        if at < len(script.moves) and not _on(script.moves[at], kind):
            # the model made a move itself: if it did what the recipe's move does, the
            # screen now matches the move after it
            ahead = script.moves[at + 1] if at + 1 < len(script.moves) else None
            caught_up = _on(ahead, kind) if ahead else _ends_on(script, kind)
            if journey_id not in self._handed or not caught_up:
                self._model(journey_id)
                return None
            at += 1
        if at >= len(script.moves):
            self._at[journey_id] = at
            if journey_id in self._off_recipe or not _ends_on(script, kind):
                self._model(journey_id)       # how it ended is the model's to say
                return None
            return Turn(screen=script.end_name, thinking=REPLAYED,
                        state=JourneyState.COMPLETED, note=script.outcome, ops=(),
                        action=Action(ActionType.WAIT))
        move = script.moves[at]
        action = _action(move, obs) if usable(move) else None
        if action is None:
            self._model(journey_id)
            return None
        self._at[journey_id] = at + 1
        self._handed.discard(journey_id)
        self.replayed += 1
        return Turn(screen=move.name, thinking=REPLAYED, state=JourneyState.WORKING, note="",
                    ops=(), action=action)

    def missed(self, journey_id: str) -> None:
        """The replayed move did not reach the phone (the guard refused it, or the screen
        changed under it): the model decides the next move."""
        if journey_id in self._scripts:
            self._model_once.add(journey_id)
            self._off_recipe.add(journey_id)

    def _model(self, journey_id: str) -> None:
        """The model decides this move, and so the journey's end is its to judge."""
        self._handed.add(journey_id)
        self._off_recipe.add(journey_id)


def _on(move: Recorded, kind: str) -> bool:
    return kind_of(move.screen.elements) == kind


def _ends_on(script: Script, kind: str) -> bool:
    return script.end is not None and kind_of(script.end.elements) == kind


def _action(move: Recorded, obs: Observation) -> Action | None:
    kind = ActionType(move.kind)
    if kind is ActionType.BACK:
        return Action(kind)
    if kind is ActionType.SCROLL:
        return Action(kind, direction=move.direction or "down")
    element = locate(move, obs)
    if element < 0:
        return None
    return Action(kind, element=element, text=move.text, submit=move.submit)


def locate(move: Recorded, obs: Observation) -> int:
    """Where the control `move` used is on `obs`: its place in `obs.elements`, or -1.
    Found without its words: the same identity, at the same place among its like."""
    used = next((e for e in move.screen.elements if e.index == move.target), None)
    if used is None or used.area <= 0:
        return -1
    before = _like(move.screen, identity(move.screen, *used.center))
    taker = receiver(move.screen, *used.center)
    if taker not in before:
        return -1
    now = _like(obs, identity(move.screen, *used.center))
    place = before.index(taker)
    if place >= len(now):
        return -1
    return obs.elements.index(now[place])


def _like(obs: Observation, ident: str) -> list[Element]:
    """The controls of `obs` with the identity `ident`, in reading order."""
    if not ident:
        return []
    found = [e for e in obs.elements
             if e.area > 0 and (e.clickable or e.long_clickable or e.editable)
             and receiver(obs, *e.center) is e and identity(obs, *e.center) == ident]
    return sorted(found, key=lambda e: (e.bounds[1], e.bounds[0]))
