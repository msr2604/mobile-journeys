"""A lesson: one suggested change to journey itself, with the facts behind it.

Lessons are proposals for a person. Nothing here changes a prompt, a guard rule or any
code: a lesson is filed, a person accepts or rejects it, and an accepted one is carried out
by a developer, with a test, like any other change. The file only keeps the record.

A lesson is about journey, so it must hold for any app on any platform: it says why
(`beyond`), and the record shows how many different apps have raised it (`apps`). One app
is where a lesson starts; the same lesson from a second app is the evidence that it is
general.
"""

import fcntl
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from journey_core.book import write_json
from journey_core.errors import ConfigError

SCHEMA = 1
RECURRING = 2                # seen in this many runs: unlikely to be a one-off
GENERAL = 2                  # raised by this many different apps: not about one app


class Area(StrEnum):
    """The part of journey a lesson is about."""

    RESEARCH = "research"            # how journeys are found from public information
    EXPLORER = "explorer"            # how the agent is told to walk the app
    GUARD = "guard"                  # what the safety guard refuses or lets through
    VERIFIER = "verifier"            # the second look at "completed"
    SOURCES = "sources"              # checking quotes against cited pages
    STOPPING = "stopping"            # when the loops stop
    SPEED = "speed"
    OTHER = "other"


class Decision(StrEnum):
    PROPOSED = "proposed"            # waiting for a person
    ACCEPTED = "accepted"            # a person agreed; not yet carried out
    REJECTED = "rejected"
    DONE = "done"                    # carried out by a developer


@dataclass(frozen=True, slots=True)
class Lesson:
    id: str
    area: Area
    title: str
    problem: str                     # what happened, in plain words
    proposal: str                    # what to change in journey
    test: str                        # how to tell the change worked
    confidence: str                  # low, medium or high
    signals: tuple[dict[str, Any], ...]      # the counted facts it rests on, as they were
    seen_in: tuple[dict[str, str], ...] = field(default=())   # the runs that raised it
    decision: Decision = Decision.PROPOSED
    note: str = ""                   # the person's note with the decision
    decided_at: str = ""
    beyond: str = ""                 # why the change helps on other apps and platforms

    @property
    def recurring(self) -> bool:
        return len(self.seen_in) >= RECURRING

    @property
    def apps(self) -> tuple[str, ...]:
        """The different apps whose runs raised this lesson."""
        return tuple(sorted({s["app"] for s in self.seen_in if s.get("app")}))

    @property
    def platforms(self) -> tuple[str, ...]:
        return tuple(sorted({s["platform"] for s in self.seen_in if s.get("platform")}))

    @property
    def reach(self) -> str:
        """How widely it has been seen, in words: one app is not yet evidence that a
        lesson is general."""
        apps = self.apps
        if len(apps) >= GENERAL:
            return f"seen in {len(apps)} apps ({', '.join(apps)})"
        return f"seen in 1 app only so far ({apps[0]})" if apps else "not seen in a run"

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "recurring": self.recurring, "apps": list(self.apps),
                "platforms": list(self.platforms)}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Lesson":
        return cls(id=raw["id"], area=Area(raw["area"]), title=raw["title"],
                   problem=raw.get("problem", ""), proposal=raw.get("proposal", ""),
                   test=raw.get("test", ""), confidence=raw.get("confidence", "low"),
                   signals=tuple(raw.get("signals", ())), seen_in=tuple(raw.get("seen_in", ())),
                   decision=Decision(raw.get("decision", "proposed")),
                   note=raw.get("note", ""), decided_at=raw.get("decided_at", ""),
                   beyond=raw.get("beyond", ""))


def lesson_id(area: Area, signal_id: str) -> str:
    """One lesson per (area, main signal): a later run that raises the same thing adds to
    the same lesson instead of filing it again under new words. (A different proposal
    after a person decided gets its own id; see `LessonBook.file`.)"""
    return re.sub(r"[^a-z0-9]+", "-", f"{area.value}-{signal_id}".lower()).strip("-")


def _family(ident: str) -> str:
    """The id a lesson's family started from: "explorer-unverified-claims--2" ->
    "explorer-unverified-claims". `lesson_id` never makes "--", so the suffix is unambiguous."""
    return ident.split("--", 1)[0]


def _words(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _only_from(old: "Lesson", apps: tuple[str, ...]) -> bool:
    """Every app on the lesson `old` is one of `apps` (the apps now asking), and there is
    one: its wording is still theirs alone to change."""
    return bool(old.apps) and set(old.apps) <= set(apps)


def _run(sighting: dict[str, str]) -> tuple[str, ...]:
    """Which run a sighting is: reflecting on one run twice is one sighting, not two."""
    if sighting.get("run_id"):
        return (sighting.get("app", ""), sighting.get("platform", ""), sighting["run_id"])
    return tuple(f"{k}={v}" for k, v in sorted(sighting.items()))


class LessonBook:
    """The lessons on file (one JSON file for the whole workspace)."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def all(self) -> list[Lesson]:
        """The lessons on file. A damaged file is a ConfigError that names it (never a
        traceback): it is the person's to fix or delete."""
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return [Lesson.from_dict(item) for item in raw.get("lessons", [])]
        except (ValueError, TypeError, KeyError, AttributeError) as err:
            raise ConfigError(f"{self._path} is damaged ({type(err).__name__}: {err}); fix "
                              "it, or delete it to start the lessons again") from err

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """One change at a time: two runs that end together both keep what they filed."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path.with_name(self._path.name + ".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def get(self, lesson_id_: str) -> Lesson | None:
        return next((x for x in self.all() if x.id == lesson_id_), None)

    def file(self, lesson: Lesson) -> Lesson:
        """Add a lesson, or add this run to one already on file. Returns the lesson on file.

        The lessons with the same (area, main signal) are one family: `lesson.id`, then
        `--2`, `--3`... A lesson goes to the one in its family that proposes the same change,
        else to the family's open one (which takes the newer wording). A lesson a person has
        decided on keeps its decision and its wording, and takes only the sighting; a
        different proposal after a decision is a new lesson of its own, never swallowed.
        Nor is another app's different proposal: the open one takes new wording only while
        the app asking is the only app on it. Once two apps share a lesson its wording is
        fixed, and a different proposal from either is a new lesson, so "seen in 2 apps"
        means two apps asked for the same change."""
        with self._locked():
            return self._file(lesson)

    def _file(self, lesson: Lesson) -> Lesson:
        lessons = self.all()
        family = [i for i, old in enumerate(lessons) if _family(old.id) == lesson.id]
        same = [i for i in family if _words(lessons[i].proposal) == _words(lesson.proposal)]
        open_ = [i for i in family if lessons[i].decision is Decision.PROPOSED
                 and (not lesson.apps or _only_from(lessons[i], lesson.apps))]
        if not same and not open_:
            taken = {lessons[i].id for i in family}
            ident, n = lesson.id, 2
            while ident in taken:
                ident, n = f"{lesson.id}--{n}", n + 1
            filed = replace(lesson, id=ident)
            lessons.append(filed)
            self._save(lessons)
            return filed
        target = (same or open_)[0]
        old = lessons[target]
        runs = {_run(s) for s in old.seen_in}
        sightings = old.seen_in + tuple(s for s in lesson.seen_in if _run(s) not in runs)
        base = replace(lesson, id=old.id) if old.decision is Decision.PROPOSED else old
        lessons[target] = replace(base, seen_in=sightings, decision=old.decision,
                                  note=old.note, decided_at=old.decided_at)
        self._save(lessons)
        return lessons[target]

    def decide(self, lesson_id_: str, decision: Decision, note: str, at: str) -> Lesson | None:
        with self._locked():
            return self._decide(lesson_id_, decision, note, at)

    def _decide(self, lesson_id_: str, decision: Decision, note: str,
                at: str) -> Lesson | None:
        lessons = self.all()
        for i, old in enumerate(lessons):
            if old.id == lesson_id_:
                lessons[i] = replace(old, decision=decision, note=note, decided_at=at)
                self._save(lessons)
                return lessons[i]
        return None

    def _save(self, lessons: list[Lesson]) -> None:
        write_json(self._path, {"schema": SCHEMA, "lessons": [x.to_dict() for x in lessons]})
