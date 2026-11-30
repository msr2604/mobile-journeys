"""Replaying an earlier walk's moves instead of deciding them again.

A journey that was already walked has a recipe: on this kind of screen, press that
control; type these words there; scroll down. A walk made later to see the same journey
another way (in dark mode, with the largest text, in another language) does not need the
model to work the route out again. It follows the recipe, and the model is asked only
where the app no longer matches it.

One move is replayed only when both hold:

- the screen in front is the same screen the move was made on, by its frame: the ids the
  app gave its own controls, never its words, nor what a web page in it shows. Nearly
  all the same ids is the same screen (`PlatformProfile.same_frame`): a search box that
  shows its "clear" button this time is still the search screen
- the control the move used can be found again without its words (its id, or where it
  sits: `journey.safety.identity.identity`), at the same place among its like

Otherwise the replayer says nothing and the model decides that move as in any walk. The
replay finds its place in the recipe again from the screen in front:

- the screen of the move in hand: that move is next. Unless the model has just made a
  move on this very screen, which may have been that move. Then the control says whether
  it was (a switch that is now on, a field that now holds the text); where it does not
  show, the model goes on deciding, so that nothing is pressed twice.
- the screen of one of the next few moves: the moves before it are not needed (a tip
  that did not show this time) or the model has made them. The recipe goes on from there.
- the screen the last move was made on: that move did not hold (a menu closed again).
  Nothing is skipped; the model decides.

A replayed move that did not reach the phone has not been made: it stays the move in
hand.

A replayed move is an ordinary move. It is handed to the executor like one the model
chose, so the guard checks it before it reaches the phone, and it is recorded the same
way. When every move of the recipe was replayed and reached the phone, and the screen is
the kind the earlier walk ended on, the journey is called completed, which starts the
second look as for any walk: replaying never decides that a journey worked, it only gets
there. If the model had to make even one move, a move was skipped, or one replayed move
did not reach the phone, the replayer does not say how the journey ended: the model does,
from what it sees.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from journey.explore.turn import Action, ActionType, JourneyState, Turn
from journey.platform import ANDROID, PlatformProfile
from journey.safety.identity import SCREEN_ONLY, identity, receiver
from journey.screen import Element, Observation

Elements = tuple[Element, ...]

REPLAYED = "replayed from the light walk"
PRESSES = (ActionType.TAP, ActionType.LONG_PRESS, ActionType.TYPE, ActionType.CLEAR)
# A wait and a restart are made again as they were: they need no control, and a recipe
# that stopped at one would hand every move after it to the model.
PLAIN = (ActionType.BACK, ActionType.WAIT, ActionType.RESTART)
REPLAYABLE = (*PRESSES, ActionType.SCROLL, *PLAIN)
LOOK_AHEAD = 3               # how many moves ahead the screen in front may be the screen of
ROW_SLACK = 0.5              # of a row's height: how far a list's row may sit from where it was


@dataclass(frozen=True, slots=True)
class Recorded:
    """One move of an earlier walk."""

    screen: Observation          # the screen it was made on
    name: str                    # what that screen was called
    kind: str                    # tap, long_press, type, clear, scroll, back, wait, restart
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

    def __init__(self, scripts: Mapping[str, Script],
                 platform: PlatformProfile = ANDROID, optional: bool = False) -> None:
        """`optional`: a move whose screen did not show this time is not needed (a dialog
        an app shows only sometimes), so skipping it still leaves the recipe whole."""
        self._scripts = scripts
        self._platform = platform
        self._optional = optional
        self._at: dict[str, int] = {}            # the next move of each journey's recipe
        self._handed: dict[str, Elements] = {}   # the model made the last move: on which screen
        self._model_once: set[str] = set()       # a replayed move missed: the model's turn
        self._off_recipe: set[str] = set()       # the recipe alone did not make this walk
        self._out: dict[str, int] = {}           # the move handed out last, until it is known
        self.replayed = 0                        # to have reached the phone

    def begin(self, journey_id: str) -> None:
        """A walk of `journey_id` starts (again): its recipe starts from the top."""
        for held in (self._at, self._handed, self._out):
            held.pop(journey_id, None)
        for marked in (self._model_once, self._off_recipe):
            marked.discard(journey_id)

    def next(self, journey_id: str, obs: Observation) -> Turn | None:
        """The next move for `journey_id` on the screen `obs`, or None when the model
        must decide it."""
        script = self._scripts.get(journey_id)
        if script is None:
            return None
        self._out.pop(journey_id, None)          # the move before this one reached the phone
        kind = obs.elements
        at = None
        if journey_id in self._model_once:       # a replayed move just missed
            self._model_once.discard(journey_id)
        else:
            at = self._place(journey_id, script, obs, kind)
        if at is None:
            self._model(journey_id, kind)
            return None
        self._at[journey_id] = at
        if at >= len(script.moves):
            if journey_id in self._off_recipe or not _ends_on(script, kind, self._platform):
                self._model(journey_id, kind)    # how it ended is the model's to say
                return None
            return Turn(screen=script.end_name, thinking=REPLAYED,
                        state=JourneyState.COMPLETED, note=script.outcome, ops=(),
                        action=Action(ActionType.WAIT))
        move = script.moves[at]
        action = _action(move, obs, self._platform) if usable(move) else None
        if action is None:
            self._model(journey_id, kind)
            return None
        self._at[journey_id] = at + 1
        self._out[journey_id] = at
        self._handed.pop(journey_id, None)
        self.replayed += 1
        return Turn(screen=move.name, thinking=REPLAYED, state=JourneyState.WORKING, note="",
                    ops=(), action=action)

    def _place(self, journey_id: str, script: Script, obs: Observation,
               kind: Elements) -> int | None:
        """Where the recipe stands on the screen in front: the move to make next (its
        place in the recipe; past the last one when the recipe is through). None when
        the screen does not say, and the model must decide."""
        moves, platform = script.moves, self._platform
        at = self._at.get(journey_id, 0)
        if at >= len(moves):
            return at
        model_was_on = self._handed.get(journey_id)      # None: the last move was replayed
        if _on(moves[at], kind, platform):
            if model_was_on is None or not platform.same_frame(model_was_on, kind):
                return at                        # the recipe, or the model, led here
            # the model has just made a move on this very screen: was it this one?
            made = _made(moves[at], _after(script, at), obs, platform)
            if made is None:
                return None                      # the control does not show it: not twice
            return at + 1 if made else at
        # another screen than the move in hand was made on
        made_it = model_was_on is not None and _on(moves[at], model_was_on, platform)
        if at > 0 and _on(moves[at - 1], kind, platform) and not made_it:
            return None                          # the last move did not hold: skip nothing
        for ahead in range(at + 1, min(at + 1 + LOOK_AHEAD, len(moves))):
            if _on(moves[ahead], kind, platform):
                if not (made_it and ahead == at + 1) and not self._optional:
                    self._off_recipe.add(journey_id)     # moves were skipped, not made
                return ahead
        if at == len(moves) - 1 and made_it and _ends_on(script, kind, platform):
            return len(moves)                    # the model made the recipe's last move
        return None

    def missed(self, journey_id: str) -> None:
        """The replayed move did not reach the phone (the guard refused it, or the screen
        changed under it). It has not been made: it stays the move in hand, and the model
        decides the next move."""
        if journey_id not in self._scripts:
            return
        handed_out = self._out.pop(journey_id, None)
        if handed_out is not None:
            self._at[journey_id] = handed_out
            self.replayed -= 1
        self._model_once.add(journey_id)
        self._off_recipe.add(journey_id)

    def _model(self, journey_id: str, kind: Elements) -> None:
        """The model decides this move, on this screen, and so the journey's end is its to
        judge."""
        self._handed[journey_id] = kind
        self._off_recipe.add(journey_id)


def _after(script: Script, at: int) -> Observation | None:
    """The screen the earlier walk saw after it made move `at`."""
    return script.moves[at + 1].screen if at + 1 < len(script.moves) else script.end


def _made(move: Recorded, after: Observation | None, obs: Observation,
          platform: PlatformProfile) -> bool | None:
    """Has `move` already been made on `obs`, a screen of the frame it was made on? Told
    from the control it used, where the control shows it: checked or not, selected or not,
    what it says, what is typed in it. True or False when the control on `obs` looks as it
    did after or before the move in the earlier walk; None when it looks the same before
    and after (a plain button), or like neither."""
    if after is None or not usable(move) or ActionType(move.kind) not in PRESSES:
        return None
    if not platform.same_frame(after.elements, move.screen.elements):
        return False                             # the move leaves this screen: still here
    was, then, now = (_state(move, screen, platform) for screen in (move.screen, after, obs))
    if was is None or then is None or now is None or was == then:
        return None
    return True if now == then else False if now == was else None


def _state(move: Recorded, screen: Observation, platform: PlatformProfile
           ) -> tuple[bool, bool, str, str] | None:
    """What the control `move` used shows on `screen` (None when it is not found there)."""
    index = locate(move, screen, platform)
    if index < 0:
        return None
    control = screen.elements[index]
    return control.checked, control.selected, control.text, control.desc


def missing_from(before: Observation, index: int, after: Observation,
                 platform: PlatformProfile = ANDROID) -> str:
    """The name of the control `index` of `before`, when `after` (the same screen seen
    another way) does not have it. "" when it is there, and "" when that cannot be told:
    only a control with an id of its own, or holding a text with one, can be found again
    for certain. One named by its place would be "missing" whenever the layout shifts."""
    used = next((e for e in before.elements if e.index == index), None)
    if used is None or used.area <= 0:
        return ""
    name = identity(before, *used.center, platform)
    if not name or "|" in name:                  # named by its place: not for certain
        return ""
    there = any(e.area > 0 and identity(after, *e.center, platform) == name
                for e in after.elements)
    return "" if there else (used.label.strip() or used.short_id)


def _on(move: Recorded, kind: Elements, platform: PlatformProfile) -> bool:
    """`kind` (a screen's elements) is the screen `move` was made on."""
    return platform.same_frame(move.screen.elements, kind)


def _ends_on(script: Script, kind: Elements, platform: PlatformProfile) -> bool:
    return script.end is not None and platform.same_frame(script.end.elements, kind)


def _action(move: Recorded, obs: Observation, platform: PlatformProfile) -> Action | None:
    kind = ActionType(move.kind)
    if kind in PLAIN:
        return Action(kind)
    if kind is ActionType.SCROLL:
        return Action(kind, direction=move.direction or "down")
    element = locate(move, obs, platform)
    if element < 0:
        return None
    return Action(kind, element=element, text=move.text, submit=move.submit)


def locate(move: Recorded, obs: Observation, platform: PlatformProfile = ANDROID) -> int:
    """Where the control `move` used is on `obs`: its place in `obs.elements`, or -1.
    Found without its words: the same identity, at the same place among its like. A row
    of a list that has no id of its own must also sit where it sat on the screen. A
    control with no id around it at all (a dialog drawn without ids) has only its screen
    and its place to go by, which another dialog of the same shape shares: it must also
    say the same words."""
    used = next((e for e in move.screen.elements if e.index == move.target), None)
    if used is None or used.area <= 0:
        return -1
    ident = identity(move.screen, *used.center, platform)
    before = _like(move.screen, ident, platform)
    taker = receiver(move.screen, *used.center)
    if taker not in before:
        return -1
    now = _like(obs, ident, platform)
    place = before.index(taker)
    if place >= len(now):
        return -1
    found = now[place]
    if f"|{SCREEN_ONLY}>" in ident and found.label.strip() != taker.label.strip():
        return -1                    # named by its screen and place alone: its words too
    if ident.endswith(">row"):
        # a row of a list with no id is "the second row" only: it is the same row when it
        # sits where it sat. A list that came to rest elsewhere has another row there.
        height = max(1, taker.bounds[3] - taker.bounds[1])
        if abs(found.bounds[1] - taker.bounds[1]) > ROW_SLACK * height:
            return -1
    return obs.elements.index(found)


def _like(obs: Observation, ident: str, platform: PlatformProfile) -> list[Element]:
    """The controls of `obs` with the identity `ident`, in reading order."""
    if not ident:
        return []
    found = [e for e in obs.elements
             if e.area > 0 and (e.clickable or e.long_clickable or e.editable)
             and receiver(obs, *e.center) is e
             and _same_name(identity(obs, *e.center, platform), ident)]
    return sorted(found, key=lambda e: (e.bounds[1], e.bounds[0]))


def _same_name(a: str, b: str) -> bool:
    """Two identities name the same control. One that says where a control sits also names
    its screen, by the frame to the last id. Here the two screens were already found to
    be the same screen (nearly all the same ids), so only the place is compared: a list of
    results is the same list when the search box above it shows one button more."""
    if "|" in a and "|" in b:
        return a.partition("|")[2] == b.partition("|")[2]
    return a == b
