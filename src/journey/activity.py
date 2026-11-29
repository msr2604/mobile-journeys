"""What a journey command is doing right now, written down by the command itself.

A command that takes a while (research, a walk, a build of modules) keeps one small file
next to the app's journey list, `activity.json`: its plan as a list of steps, which step it
is on, how far that step is, and how it ended. The dashboard and `journey status` show
progress from this record and from nothing else, so they never have to guess from side
effects what is going on.

    with running(space, "build", "Modules run") as activity:
        activity.plan([("walk:plain", "Plain walk"), ("judge", "Modules")])
        activity.step("walk:plain")
        ...
        activity.step("judge")
        activity.progress(3, 30, "Save an article")
        activity.note("paused: the plan's limit was reached")     # how a stage ended

The record carries the process id, so a reader can tell a command that is still running
from one that died without saying so. One command runs per app at a time; a second one
that starts while the first is alive does not write over its record (it fails a moment
later on the app's lock anyway).

Steps are named by a key: "research", "source", "explore" (the walk of the whole list),
"wrap" (coverage, report and lessons), "walk:<walk>" (a walk made for modules) and "judge".

Depends on: journey.book (its atomic file write) and journey.workspace only.
"""

import json
import os
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from journey.book import write_json
from journey.workspace import AppSpace

SCHEMA = 1
RUNNING, DONE, PAUSED, FAILED, STOPPED = "running", "done", "paused", "failed", "stopped"
NOW, TODO = "now", "todo"                      # a step's status, with DONE

Clock = Callable[[], datetime]


def how_ended(stopped: str) -> str:
    """What a stage's own account of how it ended means: DONE (it ran its course), PAUSED
    (the plan's limit: run it again later), FAILED (the model or the phone kept failing)
    or STOPPED (a person asked)."""
    if stopped.startswith("paused"):
        return PAUSED
    if "in a row" in stopped or stopped.startswith("failed"):
        return FAILED
    return STOPPED if stopped.startswith(("stopped by a person", "interrupted")) else DONE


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

    def begin(self, command: str, title: str, steps: Sequence[tuple[str, str]] = ()) -> None:
        there = read(self._path)
        if (there is not None and not there.get("ended_at") and there.get("pid") != self._pid
                and alive(int(there.get("pid") or 0))):
            self._mute = True
            return
        now = _stamp(self._clock)
        self._data = {"schema": SCHEMA, "command": command, "title": title, "pid": self._pid,
                      "state": RUNNING, "outcome": "", "started_at": now, "updated_at": now,
                      "ended_at": "", "steps": []}
        self.plan(steps)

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
            return
        now = _stamp(self._clock)
        state = state or self._worst
        for s in self._steps():
            if s["status"] == NOW:
                s.update(status=DONE if state == DONE else NOW, ended_at=now)
        self._data.update(state=state, ended_at=now,
                          outcome=(outcome or self._data.get("outcome", ""))[:300])
        self._write()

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
    except BaseException as err:
        activity.end(FAILED, f"failed: {err}")
        raise
    else:
        activity.end()
    finally:
        _OPEN.pop(path, None)
