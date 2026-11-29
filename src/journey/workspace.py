"""Where everything journey writes lives. One place knows the folder layout.

    <home>/apps/<app>/<platform>/book.json        the journey list (live views read this)
    <home>/apps/<app>/<platform>/events.jsonl     every change to it, in order
    <home>/apps/<app>/<platform>/research/        raw research replies, for audit
    <home>/apps/<app>/<platform>/source.json      screens and paths counted from source
    <home>/apps/<app>/<platform>/answer_key.json  the truth, written by a person (score)
    <home>/apps/<app>/<platform>/results.json     what the modules said (journey.builder)
    <home>/apps/<app>/<platform>/walks/<walk>/    walks made for modules: by ear, dark...
    <home>/apps/<app>/<platform>/runs/<run>/      one exploration: steps, shots, coverage
    <home>/sources/<owner>_<repo>/                source checkouts
    <home>/lessons.json                           suggested changes to journey itself
    <home>/apps.toml                              your own apps (journey.catalog)
"""

import re
from dataclasses import dataclass
from pathlib import Path

from journey.catalog import App, Platform

CAPTURE_WALK = "capture"


@dataclass(frozen=True, slots=True)
class AppSpace:
    """The folder of one app on one platform."""

    root: Path

    @property
    def book(self) -> Path:
        return self.root / "book.json"

    @property
    def events(self) -> Path:
        return self.root / "events.jsonl"

    @property
    def research(self) -> Path:
        return self.root / "research"

    @property
    def source(self) -> Path:
        return self.root / "source.json"

    @property
    def answer_key(self) -> Path:
        return self.root / "answer_key.json"

    @property
    def results(self) -> Path:
        """What the modules said about this app's journeys (journey.builder)."""
        return self.root / "results.json"

    @property
    def activity(self) -> Path:
        """What the command working on this app is doing right now (journey.activity)."""
        return self.root / "activity.json"

    def walk(self, kind: str) -> "AppSpace":
        """A scratch space for walks made for modules (by ear, large text, another
        language...): its own copy of the journey list and its own runs, so the real ones
        are not touched. "language=fr" lives in the folder "language-fr"."""
        return AppSpace(self.root / "walks" / re.sub(r"[^\w.-]+", "-", kind).strip("-"))

    @property
    def captures(self) -> "AppSpace":
        """Where the second pass lives: the saved route followed again, keeping each
        screen in dark mode, with larger text, in another language."""
        return self.walk(CAPTURE_WALK)

    @property
    def runs(self) -> Path:
        return self.root / "runs"

    def run(self, run_id: str) -> "RunSpace":
        return RunSpace(self.runs / run_id)

    def latest_run(self) -> "RunSpace | None":
        if not self.runs.is_dir():
            return None
        runs = sorted(p for p in self.runs.iterdir() if p.is_dir())
        return RunSpace(runs[-1]) if runs else None


@dataclass(frozen=True, slots=True)
class RunSpace:
    """The folder of one exploration run."""

    root: Path

    @property
    def meta(self) -> Path:
        return self.root / "run.json"

    @property
    def steps(self) -> Path:
        return self.root / "steps.jsonl"

    @property
    def shots(self) -> Path:
        return self.root / "shots"

    @property
    def coverage(self) -> Path:
        return self.root / "coverage.json"

    @property
    def report(self) -> Path:
        return self.root / "report.html"


@dataclass(frozen=True, slots=True)
class Workspace:
    home: Path

    def app(self, app: App, platform: Platform) -> AppSpace:
        return AppSpace(self.home / "apps" / app.id / platform.value)

    @property
    def lessons(self) -> Path:
        return self.home / "lessons.json"

    @property
    def catalog(self) -> Path:
        """Your own apps, in the format of the built-in catalog."""
        return self.home / "apps.toml"

    def checkout(self, repo: str) -> Path:
        """Where `repo` is cloned: a folder named after its address, without the scheme
        or any user name or token in it ("owner/name" -> "owner_name")."""
        address = re.sub(r"^[a-z+]+://", "", repo)
        address = re.sub(r"^[^/@]+@", "", address).removesuffix(".git")
        return self.home / "sources" / re.sub(r"[^\w.-]+", "_", address).strip("_")
