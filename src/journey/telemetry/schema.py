"""The kinds of event journey records about its own use, each a versioned dataclass, and
the envelope every one travels in.

An event says what happened to journey, never what was in an app: counts, names of
journey's own commands and signals, versions and timings. What may leave a field is
decided again in `redact.py`, from a list of its own; a field added here and not there is
dropped.
"""

from dataclasses import asdict, dataclass, field
from typing import Any, ClassVar

SCHEMA = "journey.telemetry/1"
# The lowest consent level at which a kind may be sent anywhere (docs/TELEMETRY.md). At
# "local" every kind is kept in the workspace and none is sent.
COUNTERS, SUMMARIES = 1, 2


@dataclass(frozen=True, slots=True)
class Command:
    """One run of a `journey` command: which, with which flags (names only), how it ended
    and roughly how long it took."""

    KIND: ClassVar[str] = "command"
    VERSION: ClassVar[int] = 1
    LEVEL: ClassVar[int] = COUNTERS
    command: str
    flags: tuple[str, ...] = ()
    exit_code: int = 0
    duration: str = ""               # a bucket ("1-10s"), never the exact time
    python: str = ""                 # "3.13"
    os: str = ""                     # "darwin", "linux", "win32"


@dataclass(frozen=True, slots=True)
class Error:
    """A command that ended in an exception: its type and where in journey it was raised.
    Never its message, which can hold paths, app names or screen text."""

    KIND: ClassVar[str] = "error"
    VERSION: ClassVar[int] = 1
    LEVEL: ClassVar[int] = COUNTERS
    command: str
    type: str
    frames: tuple[str, ...] = ()     # "journey/cli.py:_dispatch", journey's own only


@dataclass(frozen=True, slots=True)
class RunSummary:
    """What a walk (or a full run) came to, counted: no journey names, no screen text."""

    KIND: ClassVar[str] = "run_summary"
    VERSION: ClassVar[int] = 1
    LEVEL: ClassVar[int] = SUMMARIES
    command: str
    app: str                         # a built-in app's id, or a hash (redact.app_label)
    platform: str
    toolkit: str = ""
    ended: str = ""                  # done, paused, failed, stopped
    model: str = ""
    effort: str = ""
    prompt_versions: tuple[str, ...] = ()
    moves: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0
    screen_read_median_s: float = 0.0
    screen_read_p90_s: float = 0.0
    journeys: dict[str, int] = field(default_factory=dict)       # status -> count
    stop_reasons: dict[str, int] = field(default_factory=dict)   # Stopped -> count
    source: dict[str, int] = field(default_factory=dict)         # source.json scope counts
    signals: tuple[dict[str, Any], ...] = ()                     # {id, count, total}


@dataclass(frozen=True, slots=True)
class Score:
    """An app's numbers against the answer key a person wrote (journey.score)."""

    KIND: ClassVar[str] = "score"
    VERSION: ClassVar[int] = 1
    LEVEL: ClassVar[int] = SUMMARIES
    app: str
    platform: str
    precision: float | None = None
    recall: float | None = None
    check_accuracy: float | None = None
    judged: int = 0
    real: int = 0
    missed: int = 0
    to_judge: int = 0


@dataclass(frozen=True, slots=True)
class ReaderGap:
    """A source reader that left something unread in an app built with one toolkit."""

    KIND: ClassVar[str] = "reader_gap"
    VERSION: ClassVar[int] = 1
    LEVEL: ClassVar[int] = SUMMARIES
    toolkit: str
    platform: str
    notes: int = 0                   # how many "not read" notes, never their words
    screens_unseen: int = 0


@dataclass(frozen=True, slots=True)
class Benchmark:
    """`make bench`: source counts on the built-in apps' saved source maps and the answer
    keys' numbers, offline."""

    KIND: ClassVar[str] = "benchmark"
    VERSION: ClassVar[int] = 1
    LEVEL: ClassVar[int] = SUMMARIES
    sources: tuple[dict[str, Any], ...] = ()    # {app, platform, screens, paths, ...}
    scores: tuple[dict[str, Any], ...] = ()     # {app, platform, precision, recall, ...}


Event = Command | Error | RunSummary | Score | ReaderGap | Benchmark
KINDS: dict[str, type[Event]] = {k.KIND: k for k in (Command, Error, RunSummary, Score,
                                                    ReaderGap, Benchmark)}


def level_of(kind: str) -> int:
    """The lowest consent level at which an event of this kind may be sent."""
    return KINDS[kind].LEVEL if kind in KINDS else SUMMARIES + 1


def fields_of(event: Event) -> dict[str, Any]:
    return asdict(event)


def envelope(kind: str, body: dict[str, Any], install: str, journey_version: str,
             at: str) -> dict[str, Any]:
    """The one shape every event is kept and sent in. `body` must already be redacted."""
    return {"schema": SCHEMA, "kind": kind, "version": KINDS[kind].VERSION,
            "install": install, "journey_version": journey_version, "at": at, "body": body}
