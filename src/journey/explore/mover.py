"""One move of the explorer: look, decide, act, record.

The loop over journeys lives in `agent.py`; this is what happens inside it, once per move:

1. look at a screen that has come to rest (`settle`)
2. note which code screens are showing, for coverage (never shown to the model)
3. ask the model for one `Turn`: its verdict on the last action, what this screen is, how
   the journey stands, changes to the list, one action
4. apply the list changes to the book
5. hand the action to the `Executor` (which asks the guard), or end the walk
6. save the screenshot and log the step

It also remembers the little that the next move needs: whether the last action changed
anything (and so which presses on this screen did nothing, `no_effect`), how many moves in
a row missed, whether the guard just refused.
"""

import logging
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from journey.book import Book, Origin, Status, Stopped
from journey.book.book import Clock
from journey.catalog import App, Platform
from journey.device import uitree
from journey.device.port import Device
from journey.device.showing import parse_showing
from journey.errors import DeviceError, LLMError, NotRestoredError, PlanLimitError
from journey.explore import prompts
from journey.explore.alike import alike
from journey.explore.executor import Executor, Outcome, target_of
from journey.explore.no_effect import NoEffect
from journey.explore.recorder import Recorder, RunRecord, Step
from journey.explore.replay import Replayer
from journey.explore.second_look import SecondLooks
from journey.explore.settle import settled_look
from journey.explore.turn import TURN_SCHEMA, ActionType, JourneyState, Turn, Worked
from journey.explore.verifier import Verifier
from journey.explore.view import Probe, ScreenView, Sighted, Variant
from journey.llm import LLM, Request, ask_with_retry
from journey.platform import PlatformProfile
from journey.safety import Guard
from journey.screen import SAME_FRAME, Element, Observation
from journey.stopping import QuietWindow

log = logging.getLogger(__name__)

ACTOR = "explorer"
HISTORY = 8                      # recent moves the model is reminded of
MISSES_BEFORE_NUDGE = 2          # moves in a row that did not work before the agent is told
SETTLE_SECONDS = 3.0             # the longest it waits for a screen to stop changing
VISITED_SHOWN = 30               # screen names listed while looking around
END_STATUS = {JourneyState.COMPLETED: Status.COMPLETED, JourneyState.BLOCKED: Status.BLOCKED,
              JourneyState.NOT_AVAILABLE: Status.NOT_FOUND, JourneyState.STOPPED: Status.PARTIAL}
# the stops that are a safety limit: "blocked", whatever state the agent gave
SAFETY_STOPS = (Stopped.GUARD, Stopped.SIGN_IN, Stopped.PAYMENT, Stopped.PUBLISHING)
NO_NOTE = "no reason given"


@dataclass(frozen=True, slots=True)
class Spent:
    """What one move's model calls took."""

    seconds: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0


CAPTURE_TRIES = 2            # times a variant may fail to show before the walk stops asking
# A replayed move comes as fast as the phone answers, and an app that has just opened a
# panel may show it before it is ready to be used (a tap two seconds after a contents
# list opened did nothing; the same tap at the model's pace worked). So a replayed move
# is not made sooner than this after the move before it.
REPLAY_PACE_S = 4.0
# When the second look says the result is not shown, the agent is still on that screen: it
# may make this many more moves to show it, and the check looks once more.
SHOW_MOVES = 3
NOT_SHOWN = ("the check of your \"completed\" says the result is not shown on the screen: "
             "{why}. You have {moves} more moves to show it: close what covers it, wait for "
             "it, or scroll to it, then answer \"completed\" on the screen that shows it. "
             "If the journey is not done after all, keep going.")
# Putting the phone back makes the app draw its screen again (an article reloads), and
# with a slow screen reader the usual wait ran out before it was done: the next move was
# then made on a screen still being drawn. The look after the pictures may wait longer;
# it waits only while the screen is still changing.
RESTORED_SETTLE_S = 10.0
CLOSED = ("the screen changed while it was being photographed in other settings: a menu "
          "or sheet may have closed, or a short message may have gone away by itself. "
          "Look at the screenshot. Open it again only if the journey still needs it, and "
          "do not repeat a move that has already done its work (saved, switched, added)")


@dataclass(frozen=True, slots=True)
class LastMove:
    """The move that led to the screen now showing."""

    kind: str                    # the kind of screen it was made on
    said: str                    # the move in words: 'tap "Contents"'
    named: bool = False          # the control had a name: 'tap "More options"', not 'tap element 4'
    made_on: tuple[Element, ...] = ()    # the screen it was made on

    def keys(self) -> tuple[str, ...]:
        """How the move is known among the moves that open what a switch closes: on this
        kind of screen, and, for a named control, the words alone (see `Mover._capture`)."""
        return (f"{self.kind}\n{self.said}", *((self.said,) if self.named else ()))


@dataclass(frozen=True, slots=True)
class Moved:
    """What one move came to."""

    state: JourneyState = JourneyState.WORKING
    added: int = 0               # journeys the model added to the list this move


class Mover:
    def __init__(self, *, llm: LLM, device: Device, guard: Guard, book: Book,
                 recorder: Recorder, quiet: QuietWindow, app: App, platform: Platform,
                 record: RunRecord, clock: Clock, sleep: Callable[[float], None],
                 verifier: Verifier | None = None,
                 settle_seconds: float = SETTLE_SECONDS,
                 background_checks: bool = True, view: ScreenView | None = None,
                 probes: tuple[Probe, ...] = (), fixed_list: bool = False,
                 replayer: Replayer | None = None,
                 variants: tuple[Variant, ...] = ()) -> None:
        self._llm = llm
        self._device = device
        self._guard = guard
        self._book = book
        self._recorder = recorder
        self._quiet = quiet
        self._app = app
        self._platform = platform
        self._record = record
        self._clock = clock
        self._sleep = sleep
        self._checks = SecondLooks(verifier, book, background_checks) if verifier else None
        # a journey whose "completed" the check did not see: moves left to show it, the
        # check's reason, and what the agent said it had done
        self._showing_left: dict[str, tuple[int, str, str]] = {}
        self._ended: JourneyState | None = None     # how `_end_walk` ended the move
        self._told: list[str] = []                  # notices `_end_walk` has for the agent
        self._settle_seconds = settle_seconds
        self._view: ScreenView = view or Sighted()
        self._probes = probes
        self._fixed_list = fixed_list               # walk only what is listed: add nothing
        self._replayer = replayer                   # moves an earlier walk already made
        self._replaying = False                     # this move came from the replayer
        self._acted_at = 0.0                        # when the last move was made
        self._probed: dict[str, Any] = {}           # what the probes found on this screen
        self._variants = variants                   # other ways to show each new screen
        # each frame, and the variants it has a picture under (or will not get one)
        self._captured: dict[str, set[str]] = {}
        self._capture_failed: Counter[str] = Counter()   # per variant: could not be shown
        self._watched: set[str] = set()             # kinds of screen the probes have seen
        self._last_move: LastMove | None = None     # the move that led to this screen
        self._fragile: set[str] = set()             # moves that open what does not survive
                                                    # a switch of setting (`LastMove.keys`)
        # what a switch took off the top of a screen, leaving the screen beneath (a find
        # bar on an article): its ids, and the ids of the screen it lay on
        self._overlays: list[tuple[frozenset[str], frozenset[str]]] = []
        # the screen just captured: its frame, and under each variant what was seen and
        # whether that was the same screen
        self._variant_shots: tuple[str, dict[str, tuple[Observation, bool]]] = ("", {})
        self._settled = True
        self._restless = False                      # the last look saw it alive (`settle`)
        self._no_effect = NoEffect()                # presses that changed nothing here
        # the screen the last move was made on, and whether it was alive
        self._last_seen: tuple[Observation | None, bool] = (None, False)
        self._visited: Counter[str] = Counter()     # the agent's names for screens seen
        self._structures: set[str] = set()          # kinds of screen seen (no model)
        self._executor = Executor(device, guard, sleep)
        self._seq = 0
        self._failures = 0
        self._relooks = 0                # times the last look had to be taken again
        self._reads: list[float] = []    # seconds each full read of the screen took, this run
        self._step_reads: list[float] = []   # ...since the last step was logged
        self._last_signature = ""
        self._last_png = b""
        self._last_acted = False
        self._fresh_start = True         # the next step follows an app (re)start
        self._misses = 0                 # moves in a row the agent itself said did not work
        self._last_refused = False       # the guard refused the previous action
        self._went_out = False           # the last move ended up in another app

    @property
    def moves(self) -> int:
        """Moves made so far in this run."""
        return self._seq

    @property
    def reads(self) -> tuple[float, ...]:
        """Seconds each full read of the screen (elements + screenshot) took in this run."""
        return tuple(self._reads)

    @property
    def failures(self) -> int:
        """Model or phone failures in a row."""
        return self._failures

    def finish(self) -> None:
        """Wait for the second looks still running (the run's end). A plan limit one of
        them hit is raised here, so the run is recorded as paused, not as finished."""
        if self._checks is not None:
            self._checks.finish()
            self._checks.raise_if_failed()

    def start_walk(self, journey_id: str) -> None:
        """A walk of one journey begins: what the last walk left behind does not carry
        over (a refusal at its end, a run of misses, where its recipe stood)."""
        self._last_refused = self._went_out = False
        self._misses = 0
        self._no_effect.forget()
        self._showing_left.pop(journey_id, None)    # nothing carries over from a walk before
        if self._replayer is not None:
            self._replayer.begin(journey_id)

    def late_cost(self) -> float:
        """What second looks that finished after the last step cost."""
        return self._checks.take_cost() if self._checks is not None else 0.0

    def restart_app(self, notices: list[str]) -> None:
        """Reopen the app at its start (each walk begins from there)."""
        try:
            self._executor.restart_app()
        except DeviceError as err:
            self._failures += 1
            notices.append(f"the app could not be reopened: {err}")
        self._last_acted = False
        self._fresh_start = True
        self._last_move = None
        self._no_effect.forget()

    @property
    def last_screen(self) -> bytes:
        """The screenshot of the move just made (b"" before any)."""
        return self._last_png

    def screenshot(self) -> bytes:
        """The screen as it is now, once it has come to rest (b"" if it cannot be read)."""
        try:
            return self._look().png
        except DeviceError:
            return b""

    def move(self, focus_id: str, move: int, moves_max: int, history: list[str],
             notices: list[str], setup: bool = False, goal: str = "") -> Moved:
        """One move. `focus_id` is the journey being walked ("" when looking around
        or, with `setup`, when getting the app ready; `goal` then says what for, when it
        is not first-launch screens)."""
        if self._checks is not None:
            self._checks.raise_if_failed()
        if self._out_of_showing(focus_id):
            return Moved(JourneyState.COMPLETED)
        self._quiet.attempt_started()
        started = time.monotonic()
        try:
            obs = self._observe(notices)
            kind = uitree.structure(obs.elements)
            new_screen = int(bool(obs.elements) and kind not in self._structures)
            obs, kind = self._look_closer(obs, kind, bool(focus_id) and not setup, notices)
            showing = self._showing()        # read with the screenshot, before any action
            looked = time.monotonic()
            fresh_start, self._fresh_start = self._fresh_start, False
            turn = self._replay(focus_id, obs, setup)
            self._replaying = turn is not None
            spent = Spent()
            if turn is None:
                turn, spent = self._decide(obs, focus_id, move, moves_max, history,
                                           notices, setup, goal)
        except (LLMError, DeviceError, ValueError) as err:
            if isinstance(err, PlanLimitError | NotRestoredError):
                raise                        # no more moves: the run ends
            self._failures += 1
            log.warning("turn failed (%d in a row): %s", self._failures, err)
            notices.append(f"the last turn failed ({str(err)[:120]}); try again")
            self._quiet.attempt_failed()     # no answer is not "nothing new"
            return Moved()
        self._failures = 0
        self._structures.add(kind)               # seen, now that a move on it happened
        notices.clear()
        self._look_back(turn, history, notices)
        added = self._apply_ops(turn)
        focus = self._book.get(focus_id) if focus_id else None
        if focus is not None and focus.status in (Status.REMOVED, Status.OUT_OF_SCOPE):
            # the agent just removed the journey it was walking, or learned that it needs
            # an account: nothing left to walk
            self._quiet.attempt_finished(added, new_screen)
            return Moved(JourneyState.NOT_AVAILABLE, added)
        ending = turn.state is not JourneyState.WORKING and (focus is not None or setup)
        decided = time.monotonic()
        if ending:
            outcome = Outcome(False, turn.note or turn.state.value)
            action = "app is ready" if setup else f"journey {turn.state.value}"
        else:
            outcome, action = self._act(turn, obs, notices)
            if self._replaying and not outcome.done and self._replayer is not None:
                self._replayer.missed(focus_id)      # the model decides the next move
        timing = (round(looked - started, 1), round(time.monotonic() - decided, 1),
                  round(time.monotonic() - started, 1))
        self._record_step(focus_id, turn, obs, action, outcome, showing, fresh_start, timing,
                          spent, ending)
        notices += self._told
        history.append(f"{turn.screen}: {action} -> {outcome.detail}")
        del history[:-HISTORY]
        self._quiet.attempt_finished(added, new_screen)
        counts = focus is not None or setup    # looking around has no state to end
        # `_ended`: the check did not see the result, so the walk is not over yet
        return Moved(self._ended or (turn.state if counts else JourneyState.WORKING), added)

    def _act(self, turn: Turn, obs: Observation, notices: list[str]) -> tuple[Outcome, str]:
        """Hand the chosen action to the executor; what did not happen becomes a notice."""
        wait = REPLAY_PACE_S - (time.monotonic() - self._acted_at) if self._replaying else 0
        if wait > 0:
            self._sleep(wait)                    # see REPLAY_PACE_S
        pointed = (turn.action.type in (ActionType.TAP, ActionType.LONG_PRESS)
                   and not 0 <= turn.action.element < len(obs.elements))
        pressed = target_of(turn.action, obs)
        again = self._no_effect.refusal(turn.action.type, pressed, obs.size)
        if pointed and not self._view.points:
            outcome = Outcome(False, "refused: in this walk only the listed items can be "
                                     "used, not a point on the screen")
        elif again:
            outcome = Outcome(False, again, pressed.label if pressed else "",
                              pressed.index if pressed else -1)
        else:
            outcome = self._executor.run(turn.action, obs)
        self._no_effect.pressed(turn.action.type, pressed if outcome.done else None)
        self._acted_at = time.monotonic()
        if not outcome.done:
            notices.append(outcome.detail)
        self._after_action(notices)
        said = turn.action.describe(outcome.label)
        self._last_move = (LastMove(uitree.structure(obs.elements), said, bool(outcome.label),
                                    obs.elements) if outcome.done else None)
        return outcome, said

    def _observe(self, notices: list[str], limit: float = 0.0) -> Observation:
        obs = self._look(limit)
        if self._guard.left_app(obs.foreground):
            notices.append(self._executor.return_to_app())
            self._went_out = True
            obs = self._look()
        if self._last_acted:
            unchanged = self._unchanged(obs)
            self._no_effect.saw(not unchanged)
            if unchanged:
                notices.append("your last action changed nothing on the screen; do something "
                               "else")
        return obs

    def _unchanged(self, obs: Observation) -> bool:
        """The screen is as the last move found it. The element list alone can miss a
        change (web content, a canvas), so on a screen that held still the screenshot must
        be identical too. A screen that is alive (a live map) never gives the same picture
        twice: there it is the same when it is `alike`, ticking and small moves apart."""
        if obs.png == self._last_png and uitree.signature(obs.elements) == self._last_signature:
            return True
        last, alive = self._last_seen
        return alive and last is not None and alike(last, obs)

    @property
    def _profile(self) -> PlatformProfile:
        """The phone's platform, as the guard knows it: one profile for the whole walk."""
        return self._guard.platform

    def _look(self, limit: float = 0.0) -> Observation:
        """A look at a screen that has come to rest (see `settle`), waiting for that at
        most the walk's own setting, or `limit` seconds when that is longer. A walk that
        does not wait (0) does not wait here either."""
        wait = max(limit, self._settle_seconds) if self._settle_seconds > 0 else 0
        look = settled_look(self._device, self._sleep, wait)
        self._relooks, self._settled, self._restless = look.relooks, look.settled, look.restless
        self._reads += look.reads
        self._step_reads += look.reads
        return look.obs

    def _probe(self, obs: Observation, notices: list[str]) -> Observation:
        """Run the walk's probes on a kind of screen seen for the first time, then look
        again: a probe takes time, and the screen may have moved on."""
        found: dict[str, Any] = {}

        def look() -> Observation:               # all a probe gets: a glance, no input
            return self._device.observe(screenshot=False)

        for probe in self._probes:
            try:
                found.update(probe(look, obs) or {})
            except DeviceError as err:
                log.warning("a probe failed: %s", err)
        self._probed = found
        return self._observe(notices) if found else obs

    def _look_closer(self, obs: Observation, kind: str, in_journey: bool,
                     notices: list[str]) -> tuple[Observation, str]:
        """What each kind of screen gets the first time a journey reaches it, before the
        move is decided: the walk's probes, and a capture under each variant. Not while the
        app is being got ready, nor while looking around: those screens are in no journey.
        Returns the screen as it is afterwards, and its kind."""
        if not in_journey or not obs.elements:
            return obs, kind
        if self._probes and not self._probed and kind not in self._watched:
            self._watched.add(kind)
            obs = self._probe(obs, notices)
        if self._to_capture(self._profile.frame_of(obs.elements)):
            obs = self._capture(obs, notices)
            kind = uitree.structure(obs.elements)
        return obs, kind

    def _to_capture(self, frame: str) -> list[Variant]:
        """The variants this frame has no picture under yet. One that the phone has
        failed to show `CAPTURE_TRIES` times is not tried again in this walk."""
        have = self._captured.get(frame, set())
        return [v for v in self._variants or ()
                if v.name not in have and self._capture_failed[v.name] < CAPTURE_TRIES]

    def _capture(self, obs: Observation, notices: list[str]) -> Observation:
        """Keep a picture of this screen under every variant (dark mode, larger text,
        another language). Nothing is pressed while a variant shows. A screen is taken once
        per frame: an article is not taken again each time it has scrolled.

        Switching a setting makes an app draw its screen again, and some screens do not
        come back: an open menu or drawer closes. Each picture says whether it shows the
        same screen; one that does not is kept for a person to look at and never judged.

        When the screen is gone afterwards, nothing is pressed to bring it back. Code
        cannot tell a menu that the switch closed from a short message that went away by
        itself, and pressing "Save" a second time would undo it. The agent is told, and
        decides its next move as ever, looking at the screen.

        What does not survive one switch is not photographed under the others: once a
        picture shows another screen, the screen is gone, and the pictures after it would
        be of something else. What the same move opens is not captured again, in this
        walk, on this kind of screen. When the switch closed what a named control opened on
        top of the screen the move was made on (a menu, a panel, a find bar: the app is
        back on that screen), the same control is taken to open the same kind of thing on
        any screen ("More options" opens a menu wherever it is), and what it opens is not
        captured anywhere in this walk.
        What such a move opened is also known by its own ids, over the screen beneath:
        it is not captured again whichever move came last (a find bar stays open over
        several moves, each making a new frame).

        Putting the phone back makes the app draw the screen again; the look afterwards
        waits up to `RESTORED_SETTLE_S` for it to come to rest, so the next move is not
        made on a screen still being drawn.

        A variant the phone could not show is tried again the next time this screen is
        seen. A setting that could not be put back ends the walk (`NotRestoredError`):
        nothing is pressed on a phone that is still switched."""
        came_by = self._last_move
        frame = self._profile.frame_of(obs.elements)
        wanted = self._to_capture(frame)
        have = self._captured.setdefault(frame, set())
        counts = self._record.extra.setdefault("captures", {})
        if ((came_by is not None and self._fragile.intersection(came_by.keys()))
                or self._on_overlay(obs)):
            have.update(v.name for v in wanted)
            counts["not_tried"] = counts.get("not_tried", 0) + 1
            return obs
        taken: dict[str, tuple[Observation, bool]] = {}
        for variant in wanted:
            tally = counts.setdefault(variant.name, {"taken": 0, "lost": 0})
            try:
                with variant.shown():
                    seen = self._look()
            except NotRestoredError:
                raise
            except DeviceError as err:
                self._capture_failed[variant.name] += 1
                tally["failed"] = tally.get("failed", 0) + 1
                log.warning("could not show a screen as %s: %s", variant.name, err)
                continue
            have.add(variant.name)
            same = self._profile.same_frame(seen.elements, obs.elements)
            tally["taken" if same else "lost"] += 1
            taken[variant.name] = (seen, same)
            if not same:                         # the screen is gone: the rest would be of
                have.update(v.name for v in wanted)      # another screen
                break
        waiting, _ = self._variant_shots
        if waiting and waiting != frame:
            # pictures of another screen that no step has kept yet are dropped here, so
            # that screen is taken again the next time it is seen
            self._captured.pop(waiting, None)
        # the pictures are of the screen as it was before the phone was switched: they are
        # saved with its frame, whatever the screen has become since
        self._variant_shots = (frame, taken)
        back = self._observe(notices, RESTORED_SETTLE_S)
        if not self._profile.same_frame(back.elements, obs.elements):
            if came_by is not None:
                keys = came_by.keys()
                # back on the screen the move was made on: it opened something on top
                over = self._profile.same_frame(back.elements, came_by.made_on)
                self._fragile.update(keys if over else keys[:1])
                if over:
                    self._learn_overlay(obs, back)
            counts["closed"] = counts.get("closed", 0) + 1
            notices.append(CLOSED)
        return back

    def _learn_overlay(self, before: Observation, after: Observation) -> None:
        """The switch closed what a move opened on top of a screen, and the app is back
        on that screen: remember what was on top by its own ids (those the screen beneath
        does not have), with the screen beneath. A find bar may hide part of that screen
        (its toolbar) while it is open."""
        ids, beneath = self._profile.own_ids(before.elements), self._profile.own_ids(
            after.elements)
        if over := ids - beneath:
            self._overlays.append((over, beneath))

    def _on_overlay(self, obs: Observation) -> bool:
        """Is this screen, by its ids, what a switch closed before: all of what was on
        top, and otherwise (nearly) only ids of the screen it lay on? A find bar stays open
        over several moves, each of which makes a new frame; a menu that is a window of its
        own has no other ids at all."""
        ids = self._profile.own_ids(obs.elements)
        for over, beneath in self._overlays:
            rest = ids - over
            if over <= ids and (not rest or len(rest & beneath) / len(rest) >= SAME_FRAME):
                return True
        return False

    def _replay(self, focus_id: str, obs: Observation, setup: bool) -> Turn | None:
        """The next move of an earlier walk of this journey, when the screen matches it
        (see journey.explore.replay). None: the model decides."""
        if self._replayer is None or not focus_id or setup or not obs.elements:
            return None
        return self._replayer.next(focus_id, obs)

    def _decide(self, obs: Observation, focus_id: str, move: int, moves_max: int,
                history: list[str], notices: list[str],
                setup: bool, goal: str = "") -> tuple[Turn, Spent]:
        focus = self._book.get(focus_id) if focus_id else None
        visited = [name for name, _ in self._visited.most_common(VISITED_SHOWN)]
        described, pictures = self._view.describe(obs)
        stable, prompt = prompts.turn_parts(self._app, self._platform, obs,
                                            self._book.journeys, focus, move, moves_max,
                                            history, notices, self._book.removed,
                                            setup=setup, visited=visited, screen=described,
                                            goal=goal)
        system = prompts.system(self._profile) + (
            f"\n{self._view.rules}" if self._view.rules else "")
        reply = ask_with_retry(self._llm, Request(
            system=system, prefix=stable, prompt=prompt, schema=TURN_SCHEMA,
            images=pictures))
        return Turn.parse(reply.data), Spent(reply.seconds, reply.tokens_in,
                                             reply.tokens_out, reply.cost_usd)

    def _apply_ops(self, turn: Turn) -> int:
        added = 0
        for op in turn.ops:
            if self._fixed_list and op.op == "add":
                continue                 # this walk is of the journeys it was given, no more
            event = self._book.apply(op, ACTOR, Origin.EXPLORER)
            if event is not None and event.kind == "added":
                added += 1
        return added

    def _look_back(self, turn: Turn, history: list[str], notices: list[str]) -> None:
        """The model's own verdict on its previous action becomes what it remembers, and
        two misses in a row earn it a nudge to change course."""
        if turn.worked is Worked.FIRST or not history:
            self._misses = 0
            return
        history[-1] += f" | result: {turn.worked.value}" + (
            f" ({turn.result_note})" if turn.result_note else "")
        self._misses = self._misses + 1 if turn.worked is Worked.NO else 0
        if self._misses >= MISSES_BEFORE_NUDGE:
            notices.append(f"{self._misses} actions in a row did not do what you intended. "
                           "Stop repeating the approach: take a different route, or end "
                           "the journey with the state that fits.")

    def _after_action(self, notices: list[str]) -> None:
        self._went_out = False
        try:
            if self._guard.left_app(self._device.foreground()):
                notices.append(self._executor.return_to_app())
                self._went_out = True
        except DeviceError as err:
            notices.append(f"the phone did not respond: {err}")

    def _record_step(self, focus_id: str, turn: Turn, obs: Observation, action: str,
                     outcome: Outcome, showing: tuple[str, ...], fresh_start: bool,
                     timing: tuple[float, float, float], spent: Spent,
                     ending: bool) -> None:
        """Save the screenshot, attach it to the journey, log the step, and remember what
        the next turn needs to know about this one."""
        self._ended, self._told = None, []
        left = self._showing_left.get(focus_id)
        if left is not None and not ending:        # one of the moves to show the result
            self._showing_left[focus_id] = (left[0] - 1, left[1], left[2])
        self._seq += 1
        shot_file, thumb = self._recorder.save_shot(self._seq, obs.png)
        tree_file = self._recorder.save_tree(self._seq, obs)
        probed, self._probed = self._probed, {}
        probe_file = self._recorder.save_probe(self._seq, probed) if probed else ""
        (frame, shown), self._variant_shots = self._variant_shots, ("", {})
        variants = {name: self._recorder.save_variant(self._seq, name, seen, same, frame)
                    for name, (seen, same) in shown.items()}
        if focus_id:
            self._book.add_shot(focus_id, shot_file, turn.screen, action, turn.note, ACTOR,
                                thumb)
            if ending:
                self._end_walk(focus_id, turn)
        if turn.screen.strip():
            self._visited[turn.screen.strip()] += 1
        signature = uitree.signature(obs.elements)
        self._recorder.log_step(Step(
            seq=self._seq, at=self._stamp(), journey_id=focus_id, screen=turn.screen,
            showing=showing, thinking=turn.thinking, action=action,
            outcome=outcome.detail, done=outcome.done, shot=shot_file, signature=signature,
            thumb=thumb, prev_worked=turn.worked.value, prev_note=turn.result_note,
            fresh_start=fresh_start, look_s=timing[0], act_s=timing[1], total_s=timing[2],
            relooks=self._relooks, settled=self._settled, reads=tuple(self._step_reads),
            probe=probe_file, tree=tree_file,
            kind="" if ending else turn.action.type.value, target=outcome.target,
            text="" if ending else turn.action.text,
            submit=not ending and turn.action.submit,
            direction="" if ending else turn.action.direction,
            replayed=self._replaying,
            seconds=spent.seconds, tokens_in=spent.tokens_in, tokens_out=spent.tokens_out,
            cost_usd=round(spent.cost_usd + self.late_cost(), 4), variants=variants,
            screen_kind=self._profile.frame_of(obs.elements)))
        self._step_reads = []
        self._last_signature = signature
        self._last_png = obs.png
        self._last_seen = (obs, self._restless)
        self._last_refused = "refused by the guard" in outcome.detail
        self._last_acted = outcome.done and turn.action.type not in (
            ActionType.WAIT, ActionType.RESTART)
        if outcome.done and turn.action.type is ActionType.RESTART:
            self._fresh_start = True

    def _end_walk(self, journey_id: str, turn: Turn) -> None:
        """Record how a walk ended: why it stopped short, or, for "completed", what the
        second look made of it. The look is made at once, while the phone still shows the
        last screen. When it does not see the result, the walk is not over: the agent is
        told why and gets `SHOW_MOVES` more moves, once, to show it (`self._ended`)."""
        status = END_STATUS[turn.state]
        run_id = self._record.run_id
        if status is not Status.COMPLETED:
            reason, note = self._stop_reason(turn)
            self._book.set_status(journey_id, _stop_status(reason, status), turn.note, ACTOR,
                                  run_id, reason, note)
            return
        journey = self._book.get(journey_id)
        if self._checks is None or journey is None:
            self._book.set_status(journey_id, Status.COMPLETED, turn.note, ACTOR, run_id)
            return
        last = journey.shots[-self._checks.max_shots:]
        read = self._recorder.read_shot
        seen, why = self._checks.look(
            journey, [(f"{s.screen} (then: {s.action})", read(s.file)) for s in last])
        if seen is False and journey_id not in self._showing_left:
            self._showing_left[journey_id] = (SHOW_MOVES, why, turn.note)
            self._told.append(NOT_SHOWN.format(why=why, moves=SHOW_MOVES))
            self._ended = JourneyState.WORKING
            if self._replayer is not None:
                self._replayer.missed(journey_id)    # the model shows it, not the recipe
            return
        self._showing_left.pop(journey_id, None)
        self._close(journey_id, turn.note, bool(seen), why)

    def _stop_reason(self, turn: Turn) -> tuple[str, str]:
        """Why the walk stopped short, as one `Stopped` value and a note. The agent's own
        reason when it gave one; else what code saw: the guard refused the move before, the
        last move ended in another app, the agent kept missing. "other" always comes with
        a note: the agent's, else its note on the journey."""
        reason = turn.stopped_by
        if not reason:
            reason = (Stopped.NOT_OFFERED if turn.state is JourneyState.NOT_AVAILABLE
                      else Stopped.GUARD if self._last_refused
                      else Stopped.LEFT_APP if self._went_out
                      else Stopped.STUCK if self._misses >= MISSES_BEFORE_NUDGE
                      else Stopped.OTHER)
        note = turn.stop_note
        if reason == Stopped.OTHER and not note:
            note = turn.note or NO_NOTE
        return str(reason), note

    def end_showing(self, journey_id: str) -> bool:
        """The walk of `journey_id` is over before its moves to show the result were used
        up (it ran out of moves): it ends unverified, with the check's reason. True when
        it was in that window."""
        left = self._showing_left.pop(journey_id, None)
        if left is None:
            return False
        self._close(journey_id, left[2], False, left[1])
        return True

    def _out_of_showing(self, journey_id: str) -> bool:
        """The moves to show a result the check did not see are spent: the walk ends,
        unverified, with the check's reason. True when it ended."""
        left = self._showing_left.get(journey_id)
        if left is None or left[0] > 0:
            return False
        del self._showing_left[journey_id]
        self._close(journey_id, left[2], False, left[1])
        return True

    def _close(self, journey_id: str, note: str, seen: bool, why: str) -> None:
        """The walk is over, and the second look has had its say: "completed" when it saw
        the result, else "unverified" with its reason."""
        self._book.set_status(journey_id, Status.COMPLETED, note, ACTOR, self._record.run_id)
        self._book.set_verdict(journey_id, seen, why, "verifier")

    def _showing(self) -> tuple[str, ...]:
        """The code screens in front, for coverage. Never given to the model."""
        package = self._guard.app_package
        try:
            return parse_showing(self._device.showing(package), package)
        except DeviceError:
            return ()

    def _stamp(self) -> str:
        return self._clock().strftime("%Y-%m-%dT%H:%M:%SZ")


def _stop_status(reason: str, said: Status) -> Status:
    """How a walk that stopped short stands, by why it stopped: a safety limit is
    "blocked", a feature not found is "not found", anything else is "partial" (started,
    not finished). For "other", the state the agent gave."""
    if reason in SAFETY_STOPS:
        return Status.BLOCKED
    if reason == Stopped.NOT_OFFERED:
        return Status.NOT_FOUND
    return said if reason == Stopped.OTHER else Status.PARTIAL
