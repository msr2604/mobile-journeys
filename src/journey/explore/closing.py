"""How a walk of one journey ends: why it stopped short, or, for "completed", what the
second look made of it.

The second look is made at once, while the phone still shows the last screen. When it
does not see the result, the walk is not over: the agent is told why and gets
`SHOW_MOVES` more moves, once, to show it. When those are spent, or the walk runs out of
moves first, it ends "unverified" with the check's reason.
"""

from journey.book import Book, Status, Stopped
from journey.explore.recorder import Recorder, RunRecord
from journey.explore.replay import Replayer
from journey.explore.second_look import SecondLooks
from journey.explore.turn import JourneyState, Turn
from journey.explore.verifier import Verifier

END_STATUS = {JourneyState.COMPLETED: Status.COMPLETED, JourneyState.BLOCKED: Status.BLOCKED,
              JourneyState.NOT_AVAILABLE: Status.NOT_FOUND, JourneyState.STOPPED: Status.PARTIAL}
# the stops that are a safety limit: "blocked", whatever state the agent gave
SAFETY_STOPS = (Stopped.GUARD, Stopped.SIGN_IN, Stopped.PAYMENT, Stopped.PUBLISHING)
NO_NOTE = "no reason given"
# When the second look says the result is not shown, the agent is still on that screen: it
# may make this many more moves to show it, and the check looks once more.
SHOW_MOVES = 3
NOT_SHOWN = ("the check of your \"completed\" says the result is not shown on the screen: "
             "{why}. You have {moves} more moves to show it: close what covers it, wait for "
             "it, or scroll to it, then answer \"completed\" on the screen that shows it. "
             "If the journey is not done after all, keep going.")


class Closer:
    """Ends the walks of one run, and holds the second looks still running."""

    def __init__(self, *, book: Book, recorder: Recorder, record: RunRecord, actor: str,
                 verifier: Verifier | None, background_checks: bool,
                 replayer: Replayer | None) -> None:
        self._book = book
        self._recorder = recorder
        self._record = record
        self._actor = actor
        self._replayer = replayer
        self._checks = SecondLooks(verifier, book, background_checks) if verifier else None
        # a journey whose "completed" the check did not see: moves left to show it, the
        # check's reason, and what the agent said it had done
        self._showing_left: dict[str, tuple[int, str, str]] = {}
        self.ended: JourneyState | None = None      # how `end_walk` ended the move
        self.told: list[str] = []                   # notices `end_walk` has for the agent

    def finish(self) -> None:
        """Wait for the second looks still running (the run's end). A plan limit one of
        them hit is raised here, so the run is recorded as paused, not as finished."""
        if self._checks is not None:
            self._checks.finish()
            self._checks.raise_if_failed()

    def raise_if_failed(self) -> None:
        """A second look running in the background hit a plan limit: raise it now."""
        if self._checks is not None:
            self._checks.raise_if_failed()

    def late_cost(self) -> float:
        """What second looks that finished after the last step cost."""
        return self._checks.take_cost() if self._checks is not None else 0.0

    def forget(self, journey_id: str) -> None:
        """A new walk of the journey begins: nothing carries over from a walk before."""
        self._showing_left.pop(journey_id, None)

    def step(self, journey_id: str, ending: bool) -> None:
        """A step is being logged: what the last one told is spent, and a step that does
        not end the walk uses one of the moves to show the result."""
        self.ended, self.told = None, []
        left = self._showing_left.get(journey_id)
        if left is not None and not ending:
            self._showing_left[journey_id] = (left[0] - 1, left[1], left[2])

    def end_walk(self, journey_id: str, turn: Turn, *, refused: bool, went_out: bool,
                 stuck: bool) -> None:
        """Record how a walk ended. `refused`, `went_out`, `stuck`: what code saw of the
        last moves (the guard refused one, it ended in another app, the agent kept
        missing), for a walk that stopped short without saying why."""
        status = END_STATUS[turn.state]
        if status is not Status.COMPLETED:
            reason, note = stop_reason(turn, refused, went_out, stuck)
            self._book.set_status(journey_id, stop_status(reason, status), turn.note,
                                  self._actor, self._record.run_id, reason, note)
            return
        journey = self._book.get(journey_id)
        if self._checks is None or journey is None:
            self._book.set_status(journey_id, Status.COMPLETED, turn.note, self._actor,
                                  self._record.run_id)
            return
        last = journey.shots[-self._checks.max_shots:]
        read = self._recorder.read_shot
        seen, why = self._checks.look(
            journey, [(f"{s.screen} (then: {s.action})", read(s.file)) for s in last])
        if seen is False and journey_id not in self._showing_left:
            self._showing_left[journey_id] = (SHOW_MOVES, why, turn.note)
            self.told.append(NOT_SHOWN.format(why=why, moves=SHOW_MOVES))
            self.ended = JourneyState.WORKING
            if self._replayer is not None:
                self._replayer.missed(journey_id)    # the model shows it, not the recipe
            return
        self._showing_left.pop(journey_id, None)
        self._close(journey_id, turn.note, bool(seen), why)

    def end_showing(self, journey_id: str) -> bool:
        """The walk of `journey_id` is over before its moves to show the result were used
        up (it ran out of moves): it ends unverified, with the check's reason. True when
        it was in that window."""
        left = self._showing_left.pop(journey_id, None)
        if left is None:
            return False
        self._close(journey_id, left[2], False, left[1])
        return True

    def out_of_showing(self, journey_id: str) -> bool:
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
        self._book.set_status(journey_id, Status.COMPLETED, note, self._actor,
                              self._record.run_id)
        self._book.set_verdict(journey_id, seen, why, "verifier")


def stop_reason(turn: Turn, refused: bool, went_out: bool, stuck: bool) -> tuple[str, str]:
    """Why the walk stopped short, as one `Stopped` value and a note. The agent's own
    reason when it gave one; else what code saw: the guard refused the move before, the
    last move ended in another app, the agent kept missing. "other" always comes with
    a note: the agent's, else its note on the journey."""
    reason = turn.stopped_by
    if not reason:
        reason = (Stopped.NOT_OFFERED if turn.state is JourneyState.NOT_AVAILABLE
                  else Stopped.GUARD if refused
                  else Stopped.LEFT_APP if went_out
                  else Stopped.STUCK if stuck
                  else Stopped.OTHER)
    note = turn.stop_note
    if reason == Stopped.OTHER and not note:
        note = turn.note or NO_NOTE
    return str(reason), note


def stop_status(reason: str, said: Status) -> Status:
    """How a walk that stopped short stands, by why it stopped: a safety limit is
    "blocked", a feature not found is "not found", anything else is "partial" (started,
    not finished). For "other", the state the agent gave."""
    if reason in SAFETY_STOPS:
        return Status.BLOCKED
    if reason == Stopped.NOT_OFFERED:
        return Status.NOT_FOUND
    return said if reason == Stopped.OTHER else Status.PARTIAL
