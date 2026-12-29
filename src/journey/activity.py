"""What a journey command is doing right now, written down by the command itself.

A command that takes a while (research, a walk, a build of modules) keeps one small file
next to the app's journey list, `activity.json`: its plan as a list of steps, which step it
is on, how far that step is, and how it ended. The dashboard and `journey status` show
progress from this record and from nothing else, so they never have to guess from side
effects what is going on.

    with running(space, "build", "Modules run") as activity:
        activity.plan([("walk:light", "Light walk"), ("judge", "Modules")])
        activity.step("walk:light")
        ...
        activity.step("judge")
        activity.progress(3, 30, "Save an article")
        activity.note("paused: the plan's limit was reached")     # how a stage ended

A reader can tell a command that is still running from one that died without saying so:
for as long as it runs, the command holds a lock on a file next to the record
(`activity.lock`), and the system lets go of it the moment the process is gone, however
it went. The record carries the process id too, but that is not what liveness goes by:
a dead command's id may be given to another process. One command keeps the record per
app at a time; a second one that starts while the first is alive does not write over it.

Steps are named by a key: "research", "source", "explore" (the walk of the whole list),
"wrap" (coverage, report and lessons), "walk:<walk>" (a walk made for modules) and "judge".

Takes in:   what a running command says: its plan, the step in hand, how far it is,
            how it ended
Gives back: the record (`activity.json`) and, for a reader, whether its command is alive
Depends on: journey_core.book (its atomic file write), journey_core.errors and
journey_core.workspace
"""

import fcntl
import json
import os
import re
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from journey_core.book import write_json
from journey_core.errors import PlanLimitError
from journey_core.workspace import AppSpace

SCHEMA = 1
RUNNING, DONE, PAUSED, FAILED, STOPPED = "running", "done", "paused", "failed", "stopped"
NOW, TODO = "now", "todo"                      # a step's status, with DONE

Clock = Callable[[], datetime]
_FAILED_RX = re.compile(r"\b(?:failed|no answer)\b.*\bin a row\b")


def how_ended(stopped: str) -> str:
    """What a stage's own account of how it ended means: DONE (it ran its course), PAUSED
    (the plan's limit: run it again later), FAILED (the model or the phone kept failing,
    or the walk gave up before any journey) or STOPPED (a person asked)."""
    if stopped.startswith("paused"):
        return PAUSED
    # "the model or the phone failed 3 times in a row", "no answer from the model in 2
    # rounds in a row"; not a quiet finish ("no new journey in 2 rounds in a row")
    if stopped.startswith("failed") or _FAILED_RX.search(stopped):
        return FAILED
    # "stopped: the app cannot be used signed out without ...": the walk itself gave up
    # at the first screens, and no journey was walked
    if stopped.startswith("stopped:"):
        return FAILED
    by_a_person = ("stopped by a person", "stopped at once by a person", "interrupted")
    return STOPPED if stopped.startswith(by_a_person) else DONE


def how_run_ended(stopped: str) -> str:
    """The same, for what a saved walk says of itself (`stopped` in run.json). A run that
    never wrote how it ended was killed before it could: FAILED, not DONE."""
    return how_ended(stopped) if stopped else FAILED


def alive(pid: int) -> bool:
    """Is the process with this id still there?"""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)                        # signal 0 sends nothing: it only asks
    except ProcessLookupError:
        return False
    except PermissionError:
        return True                            # there, and someone else's
    except OSError:
        return False
    return True


LOCK_TRIES = 3               # a reader holds the lock for an instant to ask: try again


def lock_of(path: Path) -> Path:
    """The file a command holds a lock on for as long as it keeps the record at `path`."""
    return path.with_suffix(".lock")


def held(lock: Path) -> bool:
    """Does a running command hold this lock? Asked by trying to share it for an instant."""
    try:
        with lock.open("rb") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except OSError:
                return True
            fcntl.flock(handle, fcntl.LOCK_UN)
    except OSError:
        return False
    return False


def live(path: Path, record: dict[str, Any] | None) -> bool:
    """Is the command that wrote `record` still running? By its lock, when the record says
    it holds one; a record from before commands held a lock goes by its process id."""
    if record is None or record.get("ended_at"):
        return False
    if record.get("lock"):
        return held(lock_of(path))
    try:
        return alive(int(record.get("pid") or 0))
    except (TypeError, ValueError):
        return False


# Commands that may drive the phone while they run (a build can run the walk stage).
PHONE_COMMANDS = ("explore", "run", "build", "check")


def phone_in_use(home: Path) -> str | None:
    """Which running command may be driving the phone, as "explore of APP", or None. Read
    from every app's activity record under the workspace `home`."""
    for path in sorted((home / "apps").glob("*/*/activity.json")):
        record = read(path)
        if record and record.get("command") in PHONE_COMMANDS and live(path, record):
            return f"{record['command']} of {path.parent.parent.name}"
    return None


def read(path: Path) -> dict[str, Any] | None:
    """The record as plain data, or None when there is none (or it cannot be read)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("steps"), list) else None


def _stamp(clock: Clock) -> str:
    return clock().strftime("%Y-%m-%dT%H:%M:%SZ")


class Activity:
    """One command's record. Every change is written at once, whole, so a reader never
    sees half a file."""

    def __init__(self, path: Path, clock: Clock = lambda: datetime.now(UTC),
                 pid: int | None = None) -> None:
        self._path = path
        self._clock = clock
        self._pid = os.getpid() if pid is None else pid
        self._data: dict[str, Any] = {}
        self._mute = False                     # another command's record is there: hands off
        self._worst = DONE                     # the worst a stage has ended so far
        self._lock: IO[str] | None = None      # held for as long as this command runs

    def begin(self, command: str, title: str, steps: Sequence[tuple[str, str]] = ()) -> None:
        if not self._take_lock():              # another command is alive and keeps the record
            self._mute = True
            return
        now = _stamp(self._clock)
        self._data = {"schema": SCHEMA, "command": command, "title": title, "pid": self._pid,
                      "lock": True, "state": RUNNING, "outcome": "", "started_at": now,
                      "updated_at": now, "ended_at": "", "steps": []}
        self.plan(steps)

    def _take_lock(self) -> bool:
        """Take the lock that says "this command is running". False when another command
        holds it. A folder that cannot be written is no reason to fail the work: then the
        record is simply not kept."""
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle = lock_of(self._path).open("a", encoding="utf-8")
        except OSError:
            return False
        for attempt in range(LOCK_TRIES):
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                if attempt + 1 < LOCK_TRIES:
                    time.sleep(0.05)           # a reader asking, for an instant
                continue
            self._lock = handle
            return True
        handle.close()
        return False

    def _let_go(self) -> None:
        if self._lock is not None:
            try:
                fcntl.flock(self._lock, fcntl.LOCK_UN)
                self._lock.close()
            except OSError:
                pass
            self._lock = None

    def plan(self, steps: Sequence[tuple[str, str]]) -> None:
        """Add steps still to come, in order (a step already known keeps its place)."""
        known = {s["key"] for s in self._steps()}
        for key, label in steps:
            if key not in known:
                self._steps().append({"key": key, "label": label, "status": TODO,
                                      "started_at": "", "ended_at": "", "done": 0,
                                      "total": 0, "item": ""})
        self._write()

    def step(self, key: str, label: str = "", total: int = 0) -> None:
        """Start a step: the one before it is done. A step no plan named is added."""
        now = _stamp(self._clock)
        if all(s["key"] != key for s in self._steps()):
            self.plan([(key, label or key)])
        for s in self._steps():
            if s["status"] == NOW and s["key"] != key:
                s.update(status=DONE, ended_at=now)
            elif s["key"] == key and s["status"] != NOW:
                s.update(status=NOW, started_at=now, ended_at="", done=0, total=total, item="")
        self._write()

    def progress(self, done: int, total: int, item: str = "") -> None:
        """How far the step in hand is, and what it is on."""
        for s in self._steps():
            if s["status"] == NOW:
                s.update(done=done, total=total, item=item[:160])
        self._write()

    def note(self, stopped: str) -> None:
        """How a stage ended, in its own words: the command's outcome is the worst of them."""
        kind = how_ended(stopped)
        order = (DONE, STOPPED, PAUSED, FAILED)
        if kind != DONE and order.index(kind) >= order.index(self._worst):
            self._worst = kind
            if self._data:
                self._data["outcome"] = stopped[:300]
                self._write()

    def end(self, state: str = "", outcome: str = "") -> None:
        if not self._data or self._data.get("ended_at"):
            self._let_go()
            return
        now = _stamp(self._clock)
        state = state or self._worst
        for s in self._steps():
            if s["status"] == NOW:
                s.update(status=DONE if state == DONE else NOW, ended_at=now)
        self._data.update(state=state, ended_at=now,
                          outcome=(outcome or self._data.get("outcome", ""))[:300])
        self._write()
        self._let_go()

    def _steps(self) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = self._data.setdefault("steps", [])
        return steps

    def _write(self) -> None:
        if self._mute or not self._data:
            return
        self._data["updated_at"] = _stamp(self._clock)
        try:
            write_json(self._path, self._data)
        except OSError:                        # progress is a courtesy: never fail the work
            self._mute = True


_OPEN: dict[Path, Activity] = {}               # the records this process is keeping


@contextmanager
def running(space: AppSpace, command: str, title: str,
            steps: Sequence[tuple[str, str]] = ()) -> Iterator[Activity]:
    """Keep the record for the length of a command. A stage that runs inside a larger
    command (research inside `journey run`) joins the record that is already open: it adds
    its steps to the plan and the outer command ends the record."""
    path = space.activity
    outer = _OPEN.get(path)
    if outer is not None:
        outer.plan(steps)
        yield outer
        return
    activity = Activity(path)
    activity.begin(command, title, steps)
    _OPEN[path] = activity
    try:
        yield activity
    except KeyboardInterrupt:
        activity.end(STOPPED, "interrupted")
        raise
    except PlanLimitError as err:            # the plan's limit: paused, not failed
        activity.end(PAUSED, f"paused: {err}")
        raise
    except BaseException as err:
        activity.end(FAILED, f"failed: {err}")
        raise
    else:
        activity.end()
    finally:
        _OPEN.pop(path, None)
