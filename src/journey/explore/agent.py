"""Stage 3: an AI agent walks the journeys in the real app.

First it gets the app ready: past onboarding and first-launch prompts to its main screen.
Those screens belong to no journey, so they stay out of every journey's screenshot strip.
Then one loop, two modes:

- *walking*: take the most important journey not walked yet, start the app afresh (its
  data cleared, or the walk's emulator snapshot loaded again), and move through it one
  model-chosen action at a time until the model says it is completed, blocked or not
  available (or the move budget runs out). Every screen on the way is saved as that
  journey's next screenshot.
- *looking around*: when no journey is left, explore freely for things users can do that
  are not on the list. A new journey sends the loop back to walking.

In both modes the model may add, update or remove journeys from what it sees; changes land
in the book at once.

Three habits keep the walk honest:

- each turn the model first judges its own previous action against the new screen; that
  verdict, not just "the tap was sent", is what it remembers
- "completed" is a claim: a separate check looks at the last screenshots without the
  agent's notes, and the journey is "unverified" unless that check confirms it
- every walk that does not finish says what stopped it (sign-in, payment, the guard, the
  move budget...) The run ends by the shared quiet rule (journey.stopping): two minutes
of looking around with no new journey.

The agent never touches the phone itself: actions go through the executor, which asks the
guard first.

This file is the loop over journeys. What happens inside one move (look, decide, act,
record) is in `mover.py`.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

from journey.book import Book, Journey, Status, Stopped
from journey.book.book import Clock, utc_now
from journey.catalog import App, Platform
from journey.device.port import Device
from journey.errors import DeviceError, NotRestoredError, PlanLimitError
from journey.explore import prompts
from journey.explore.mover import ACTOR, SETTLE_SECONDS, Mover
from journey.explore.onboarding import BACK_TO_START
from journey.explore.recorder import Recorder, RunRecord, screen_reads
from journey.explore.replay import Replayer
from journey.explore.start_state import differs
from journey.explore.turn import JourneyState
from journey.explore.verifier import Verifier
from journey.explore.view import Probe, ScreenView, Variant
from journey.imaging import theme_of
from journey.llm import LLM
from journey.safety import Guard
from journey.screen import Observation
from journey.stopping import QuietWindow

MAX_FAILURES = 3                 # model or phone failures in a row before the run stops
SETUP_MOVES = 12                 # moves it may spend getting past first-launch screens
# Moves for a look in Settings and the overflow menus before the walks, for journeys the
# list does not have yet: research found none of them on the web (a run of Wikipedia found
# six in the app only, all in such places). Only in a walk that may add to the list.
INVENTORY_MOVES = 15
THEME_MOVES = 10                 # moves it may spend switching the app's own theme
BACK_MOVES = 5                   # moves it may spend putting the app back as the walk began
THEME_JUDGED_BY = 3              # the last screens of a journey that say which theme it is
# How the app is put back between journeys (`fresh_phone`): its data cleared, or the
# walk's emulator snapshot loaded again.
CLEAR, SNAPSHOT = "clear", "snapshot"
# What clearing cannot give back: the onboarding recipe sets again what onboarding sets
# (a region, a country), and nothing else.
CLEAR_NOTE = "settings outside onboarding are not restored by clearing data"
# What a walk without a snapshot is told: every journey starts from cleared data.
NO_SNAPSHOT = ("no snapshot: the app starts from cleared data, so set-up the snapshot had "
               "(sign-in is never done) must be redone each journey")
# A walk with no way to put the app back: it is only reopened between journeys, and what
# one journey switched in the app (its language, region, theme) is still switched.
NOT_RESET = "no reset: settings may carry between journeys"
# How a walk of named journeys ends when each of them was walked.
ONLY_DONE = "walked the named journeys"


@dataclass(frozen=True, slots=True)
class ExploreResult:
    moves: int
    stopped: str


class Explorer:
    def __init__(self, *, llm: LLM, device: Device, guard: Guard, book: Book,
                 recorder: Recorder, quiet: QuietWindow, app: App, platform: Platform,
                 record: RunRecord, max_moves_per_journey: int = 30, max_free_moves: int = 40,
                 should_stop: Callable[[], bool] = lambda: False,
                 clock: Clock = utc_now, sleep: Callable[[float], None] = time.sleep,
                 verifier: Verifier | None = None, setup_moves: int = SETUP_MOVES,
                 settle_seconds: float = SETTLE_SECONDS,
                 background_checks: bool = True, view: ScreenView | None = None,
                 probes: tuple[Probe, ...] = (), fixed_list: bool = False,
                 inventory_moves: int = INVENTORY_MOVES,
                 fresh_phone: Callable[[], None] | None = None,
                 reset_kind: str = SNAPSHOT, starts_clean: bool = True,
                 replayer: Replayer | None = None, theme: str = "",
                 theme_seen: Callable[[bytes], str] = theme_of,
                 variants: tuple[Variant, ...] = (), theme_measured: bool = False,
                 only: frozenset[str] = frozenset()) -> None:
        """`only`: walk these journeys alone (their ids), and nothing else: no look in
        Settings for more, no looking around once they are walked.

        `theme`:"light" or "dark" when the walk is to be made in that theme ("" when it
        does not matter). The phone is set by whoever starts the walk; an app that keeps a
        theme of its own is seen here, from the screenshot (`theme_seen`), and the agent
        switches it before a journey starts.

        `theme_measured`: the walk this one follows, from the same start, measured that
        the app shows that theme. Then the start screen is not asked about again (some
        apps open on a screen that is dark in every theme, and each walk would spend
        moves finding out); the screens of the journeys still say if it is not so.

        `fresh_phone`: puts the app back as the walk started, the way `reset_kind` says
        (CLEAR: its data cleared and its permissions granted again; SNAPSHOT: the emulator
        snapshot loaded again), and the walk's light mode set again. With it, every
        journey and every look around starts afresh, so nothing one journey switched in
        the app carries into the next. Without it the app is only reopened, and the run
        says so (`NOT_RESET`). `starts_clean`: the phone is already as a reset leaves it
        when the walk begins (its snapshot was just loaded); else the first journey is
        put back too."""
        self._book = book
        self._recorder = recorder
        self._quiet = quiet
        self._record = record
        self._max_moves = max_moves_per_journey
        self._max_free = max_free_moves
        self._free_left = max_free_moves     # moves left for looking around (see there)
        self._setup_moves = setup_moves
        self._only = only
        self._started: set[str] = set()   # the named journeys whose walk began in this run
        self._inventory_moves = 0 if fixed_list or only else inventory_moves
        self._fresh_phone = fresh_phone      # puts the phone back as the run started
        self._reset_kind = reset_kind
        self._clean = starts_clean       # nothing walked since the app was put back
        self._set_up = True              # ...and the app is past first-launch screens
        self._setup_acted = False        # getting ready took moves: a restored app needs them
        self._theme_from = ""            # the theme the app showed, when it had to be switched
        self._start_look: Observation | None = None  # the app's first screen, once ready
        self._back_failed = False        # the model could not put the app back as it began
        self._start_differs = ""         # how the app differs from it now, after a reset
        if fresh_phone is None:
            record.extra["not_fresh"] = NOT_RESET
        else:                            # how each journey starts afresh, and what it cost
            record.extra["restores"] = {"kind": reset_kind, "count": 0, "seconds": 0.0,
                                        **({"note": CLEAR_NOTE} if reset_kind == CLEAR else {})}
        self._should_stop = should_stop
        self._clock = clock
        self._theme = theme
        self._theme_seen = theme_seen
        self._theme_readings: list[str] = []     # the theme of each screen of this journey
        self._theme_asked = False        # the agent was asked to switch; not confirmed yet
        self._theme_stuck = False        # the app keeps the other theme: do not ask again
        # its start screen looks the same in every theme, or says nothing we need to ask
        self._start_misleads = theme_measured
        self._mover = Mover(llm=llm, device=device, guard=guard, book=book, recorder=recorder,
                            quiet=quiet, app=app, platform=platform, record=record,
                            clock=clock, sleep=sleep, verifier=verifier,
                            settle_seconds=settle_seconds,
                            background_checks=background_checks, view=view, probes=probes,
                            fixed_list=fixed_list, replayer=replayer, variants=variants)

    # ---- the loop ------------------------------------------------------------------
    def run(self) -> ExploreResult:
        self._record.started_at = self._stamp()
        self._recorder.save_run(self._record)
        self._book.reset_walks(ACTOR)        # journeys a dead run left mid-walk
        stopped = ""
        try:
            stopped = self._get_ready() or self._take_inventory()
            while not stopped:
                journey = self._next()
                stopped = self._walk(journey) if journey else \
                    ONLY_DONE if self._only else self._look_around()
        except PlanLimitError as err:
            stopped = f"paused: {err}"
        except NotRestoredError as err:      # the phone is not as a walk needs it
            stopped = f"failed: {err}"
        self._keep_theme(last=True)          # what the last journey's screens showed
        try:
            self._mover.finish()             # the second looks still running
        except PlanLimitError as err:        # the last one hit the plan's limit
            stopped = f"paused: {err}"
        late = self._mover.late_cost()
        if late:
            self._record.extra["late_cost_usd"] = round(late, 4)
        if self._mover.onboarding["by_model"]:   # the first-launch screens, as a recipe
            self._record.extra["onboarding"] = self._mover.onboarding
        reads = screen_reads(self._mover.reads)
        if reads:                            # how long the phone took to read its screen
            self._record.extra["screen_reads"] = reads
        self._record.finished_at, self._record.stopped = self._stamp(), stopped
        self._record.moves = self._mover.moves
        self._recorder.save_run(self._record)
        self._book.set_phase("explore done", stopped, ACTOR)
        return ExploreResult(self._mover.moves, stopped)

    def _get_ready(self) -> str:
        """Take the freshly opened app past onboarding to its main screen, so no journey's
        walk (or screenshot strip) starts with first-launch screens. Returns why the whole
        run must stop, or ""."""
        notices: list[str] = []
        self._mover.restart_app(notices, fresh=self._fresh_phone is not None and self._clean)
        halt = self._first_launch(notices)
        look = self._mover.last_look
        if self._fresh_phone is not None and look is not None and look.elements:
            self._start_look = look          # what each reset is compared with
        return halt or self._keep_theme()

    def _first_launch(self, notices: list[str]) -> str:
        """The moves past onboarding and first-launch prompts, from the app just opened.
        The model makes them the first time; after that they follow its recipe where the
        screens match (`onboarding.py`). Returns why the whole run must stop, or ""."""
        self._book.set_phase("explore", "getting the app ready", ACTOR)
        self._mover.begin_recipe()
        history: list[str] = []
        try:
            for move in range(self._setup_moves):
                halt = self._halt_reason()
                if halt:
                    return halt
                result = self._mover.move("", move, self._setup_moves, history, notices,
                                          setup=True)
                if result.state is not JourneyState.WORKING:
                    break                    # the main screen is showing (or cannot be reached)
                self._setup_acted = True     # a snapshot loaded again shows them again
        finally:
            self._mover.end_recipe()
        return ""

    def _back_to_start(self, notices: list[str]) -> str:
        """After a reset: is the app's first screen as it was at the start of the walk
        (`start_state.py`)? Where it is clearly not (a full map now empty), the agent gets
        a few moves to bring it back, kept as a recipe for the next resets. Where that
        does not work, the run says so, and which journeys started from the other state.
        Returns why the whole run must stop, or ""."""
        self._start_differs = ""
        if self._start_look is None:
            return ""
        now = self._mover.look_now()
        why = differs(self._start_look, now, self._mover.profile) if now is not None else ""
        note = self._record.extra.setdefault(
            "start_state", {"checked": 0, "differed": 0, "put_back": 0})
        note["checked"] += 1
        if not why:
            return ""
        note["differed"] += 1
        if not self._back_failed:
            halt, why = self._put_back(why, notices)
            if halt:
                return halt
        if why:
            self._start_differs = why
            note["note"] = why
        else:
            note["put_back"] += 1
        return ""

    def _put_back(self, why: str, notices: list[str]) -> tuple[str, str]:
        """The agent's moves (or their recipe) to bring the app back as the walk began.
        Returns why the whole run must stop (or ""), and how the app still differs ("" when
        it is back)."""
        self._book.set_phase("explore", "putting the app back as the walk began", ACTOR)
        self._mover.begin_recipe(BACK_TO_START)
        goal = prompts.back_to_start_goal(why)
        history: list[str] = []
        still = why
        try:
            for move in range(BACK_MOVES):
                halt = self._halt_reason()
                if halt:
                    return halt, why
                result = self._mover.move("", move, BACK_MOVES, history, notices, setup=True,
                                          goal=goal)
                if result.state is not JourneyState.WORKING:
                    break
            now = self._mover.look_now()
            still = differs(self._start_look, now, self._mover.profile) \
                if now is not None and self._start_look is not None else why
        finally:
            by_model = self._mover.end_recipe(worked=not still)
        if still and by_model:
            self._back_failed = True         # the model could not: it is not asked again
        self._mover.start_here(fresh=True)   # the journey starts here, as after the reset
        return "", still

    def _start(self, notices: list[str], theme: bool = True) -> str:
        """Open the app for a journey (or a look around) from the walk's start.

        A phone that was walked on since the app was put back is put back first (its data
        cleared or its snapshot loaded, then the walk's light mode), then the app opened.
        The app is then taken past its first-launch screens (always, after its data was
        cleared) and to the walk's theme again, where the start of the run had to. With no
        way to put it back the app is only reopened. `theme`: see that
        the app shows the walk's theme (for a journey; a look around does not need it).
        Returns why the whole run must stop, or ""."""
        if self._fresh_phone is None:
            self._mover.restart_app(notices)
            return self._keep_theme() if theme else ""
        if not self._clean:
            err = self._restore()
            if err:
                return (f"failed: the phone could not be put back to the {self._where}, so "
                        f"nothing more was walked on it ({err})")
        self._clean = False                  # what comes next is walked on it
        self._mover.restart_app(notices, fresh=True)
        if not self._set_up:
            return self._again_after_restore(notices, theme)
        return self._keep_theme() if theme else ""

    @property
    def _where(self) -> str:
        """What the app is put back to, in words."""
        return "snapshot" if self._reset_kind == SNAPSHOT else "app's cleared data"

    def _restore(self) -> str:
        """Put the app back as the walk began. Returns what went wrong, or ""."""
        if self._fresh_phone is None:
            return "this walk has no way to put the app back"
        began = self._clock()
        try:
            self._fresh_phone()
        except DeviceError as err:           # NotRestoredError too: nothing more is walked
            return str(err)
        note = self._record.extra.setdefault(
            "restores", {"kind": self._reset_kind, "count": 0, "seconds": 0.0})
        note["count"] += 1
        note["seconds"] = round(note["seconds"] + (self._clock() - began).total_seconds(), 1)
        self._clean, self._set_up = True, False
        return ""

    def _again_after_restore(self, notices: list[str], theme: bool) -> str:
        """What the start of the run did to the app after its snapshot, done again: past
        its first-launch screens, and its own theme switched, where either was needed.
        An app whose data was cleared shows its first-launch screens again, always.
        Returns why the whole run must stop, or ""."""
        if self._setup_acted or self._reset_kind == CLEAR:
            halt = self._first_launch(notices)
            if halt:
                return halt
            self._mover.restart_app(notices, fresh=True)
        halt = self._back_to_start(notices)
        if halt:
            return halt
        if not theme:
            return ""                        # the next journey switches the theme
        self._set_up = True
        if not self._theme:
            return ""
        self._keep_theme(last=True)          # what the journey before showed, written down
        if self._theme_from:                 # the reset brought the other theme back
            return "" if self._theme_stuck else self._switch_theme(self._theme_from, notices)
        return self._keep_theme()

    def _take_inventory(self) -> str:
        """Look in Settings and the overflow menus for journeys the list does not have, and
        add them, before any journey is walked: they are walked in this run like the rest.

        The agent is told to change nothing there, but the guard allows display settings on
        purpose, and a setting switched in this look would carry into every walk after it.
        So when the run can put the app back as it started (`fresh_phone`), it does, right
        after the look (each journey after it starts afresh anyway, `_start`). A phone that
        cannot be put back stops the run: no journey is walked on a phone that may have been
        changed.
        Returns why the whole run must stop, or "". """
        if not self._inventory_moves:
            return ""
        self._book.set_phase("explore", "looking in Settings and menus for journeys", ACTOR)
        listed = len(self._book.journeys)
        history: list[str] = []
        notices: list[str] = []
        halt = self._start(notices, theme=False)
        if halt:                                 # the app could not be put back: no look
            return halt
        for move in range(self._inventory_moves):
            halt = self._halt_reason()
            if halt:
                return halt
            result = self._mover.move("", move, self._inventory_moves, history, notices,
                                      setup=True, goal=prompts.INVENTORY_GOAL)
            if result.state is not JourneyState.WORKING:
                break
        note = {"moves": move + 1, "added": len(self._book.journeys) - listed,
                "phone_put_back": False}
        self._record.extra["inventory"] = note
        if self._fresh_phone is not None:
            err = self._restore()
            if err:
                return (f"failed: the phone could not be put back after the look in Settings "
                        f"and menus, so no journey was walked on it ({err})")
            note["phone_put_back"] = True
        return ""

    def _keep_theme(self, last: bool = False) -> str:
        """See that the app shows the theme this walk is made in. The phone is already set;
        an app with a theme setting of its own may still show the other one (and a journey
        that changes the theme leaves it so for the journeys after it). Then the agent
        switches it, as a step of its own that is in no journey's strip.

        What the app shows is judged from the last screens of the journey just walked. The
        start screen alone is only a first hint: some apps open on a screen that is dark in
        every theme. So after the agent was asked, the next journey's screens say whether
        it took; an app that still shows the other theme is not asked again.

        `last`: the walk is over; only what was seen is written down. Returns why the whole
        run must stop, or ""."""
        if not self._theme:
            return ""
        note = self._record.extra.setdefault(
            "theme", {"wanted": self._theme, "seen": "", "switched": 0})
        recent, self._theme_readings = self._theme_readings[-THEME_JUDGED_BY:], []
        sure = len(recent) == THEME_JUDGED_BY
        if sure:
            seen = max(sorted(set(recent)), key=recent.count)
        elif last or self._theme_stuck or self._start_misleads:
            return ""
        else:
            seen = self._theme_seen(self._mover.screenshot())
        if seen:
            note["seen"] = seen
        if seen in ("", self._theme):
            if seen and self._theme_asked:           # asked, and now it shows: it took
                note["switched"] += 1
                self._theme_asked = False
                if sure and not last and self._theme_seen(self._mover.screenshot()) not in (
                        "", self._theme):
                    self._start_misleads = True      # this app's start screen says nothing
            return ""
        if self._theme_asked:
            if sure:                                 # asked, walked, and still the other one
                self._theme_stuck, self._theme_asked = True, False
            return ""                                # else: the journey ahead will tell
        if last or self._theme_stuck:
            return ""
        return self._switch_theme(seen, [])

    def _switch_theme(self, seen: str, notices: list[str]) -> str:
        """Ask the agent to switch the app from the `seen` theme to the walk's, as a step
        of its own. A reset brings the `seen` one back, so then it is asked
        again (`_again_after_restore`). Returns why the run must stop, or ""."""
        self._book.set_phase("explore", f"setting the app to its {self._theme} theme", ACTOR)
        self._theme_from = seen
        goal = prompts.theme_goal(self._theme, seen)
        history: list[str] = []
        for move in range(THEME_MOVES):
            halt = self._halt_reason()
            if halt:
                return halt
            result = self._mover.move("", move, THEME_MOVES, history, notices, setup=True,
                                      goal=goal)
            if result.state is not JourneyState.WORKING:
                break
        self._mover.restart_app(notices, fresh=self._fresh_phone is not None)
        self._theme_asked = True
        return ""

    def _see_theme(self) -> None:
        """Note which theme the screen of the move just made was in."""
        if self._theme:
            seen = self._theme_seen(self._mover.last_screen)
            if seen:
                self._theme_readings.append(seen)

    def _next(self) -> Journey | None:
        """The journey to walk next. Of named ones (`only`), each once, whatever it stands
        at: it keeps its walk and its verdict until its own walk starts."""
        if not self._only:
            return self._book.next_to_walk()
        return next((j for j in self._book.journeys if j.id in self._only
                     and j.id not in self._started and j.status.live and not j.needs_account),
                    None)

    def _walk(self, journey: Journey) -> str:
        """Walk one journey to its end. Returns why the whole run must stop, or ""."""
        self._started.add(journey.id)
        run_id = self._record.run_id
        self._free_left = self._max_free     # a journey to walk: looking around may go on
        self._book.start_walk(journey.id, run_id, ACTOR)
        self._book.set_phase("explore", f"walking: {journey.name}", ACTOR)
        history: list[str] = []
        notices: list[str] = []
        self._mover.start_walk(journey.id)
        halt = self._start(notices)          # afresh, in the walk's theme
        if halt:
            self._book.set_status(journey.id, Status.PROPOSED, "", ACTOR, run_id)
            return halt
        if self._start_differs:              # it starts from another state than the rest
            self._record.extra["start_state"].setdefault("journeys", {})[journey.id] = \
                self._start_differs
        for move in range(self._max_moves):
            halt = self._halt_reason()
            if halt:
                self._book.set_status(journey.id, Status.PARTIAL, f"interrupted: {halt}",
                                      ACTOR, run_id, Stopped.INTERRUPTED)
                return halt
            try:
                result = self._mover.move(journey.id, move, self._max_moves, history, notices)
            except PlanLimitError:
                self._book.set_status(journey.id, Status.PROPOSED, "", ACTOR, run_id)
                raise                    # not walked: it stays in the queue for the next run
            self._see_theme()
            if result.state is not JourneyState.WORKING:
                return ""
        if not self._mover.end_showing(journey.id):  # a claim the check did not see stands
            self._book.set_status(journey.id, Status.PARTIAL,      # as unverified
                                  f"not finished within {self._max_moves} moves", ACTOR,
                                  run_id, Stopped.OUT_OF_MOVES)
        return ""

    def _look_around(self) -> str:
        """Explore freely until a journey to walk turns up or the quiet rule ends the run.

        The moves for looking around are a budget for the run, filled up again only when
        a journey was walked. A journey added to the list that is not walked (it needs an
        account) is no reason to start afresh: an agent that keeps finding those would
        otherwise look around for ever."""
        if self._free_left <= 0:
            return f"looked around for {self._max_free} moves and found nothing new to walk"
        self._book.set_phase("explore", "looking around for journeys not on the list", ACTOR)
        self._quiet.restart()
        history: list[str] = []
        notices: list[str] = []
        halt = self._start(notices, theme=False)     # afresh too
        if halt:
            return halt
        for move in range(self._max_free - self._free_left, self._max_free):
            halt = self._halt_reason()
            if halt:
                return halt
            self._free_left -= 1
            self._mover.move("", move, self._max_free, history, notices)
            if self._book.next_to_walk() is not None:
                return ""                # the loop walks the new (or reopened) journey next
            if self._quiet.should_stop():
                return (f"no new journey or screen for {self._quiet.quiet_for:.0f} s "
                        f"(rule: {self._quiet.seconds:.0f} s)")
        return f"looked around for {self._max_free} moves and found nothing new to walk"

    def _halt_reason(self) -> str:
        if self._should_stop():
            return "stopped by a person"
        if self._mover.failures >= MAX_FAILURES:
            return f"the model or the phone failed {MAX_FAILURES} times in a row"
        return ""

    def _stamp(self) -> str:
        return self._clock().strftime("%Y-%m-%dT%H:%M:%SZ")
