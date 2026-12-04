"""What a user journey is. Plain immutable data; no I/O, no model calls."""

import re
from dataclasses import asdict, dataclass, field, fields, replace
from enum import StrEnum
from typing import Any, Self


class Status(StrEnum):
    PROPOSED = "proposed"          # known, not yet walked in the app
    WALKING = "walking"            # the explorer is on it now
    COMPLETED = "completed"        # walked to its result, and a second look confirmed it
    UNVERIFIED = "unverified"      # the agent said "done"; the check could not confirm it
    PARTIAL = "partial"            # started, could not be finished
    BLOCKED = "blocked"            # stopped at a safety limit (publish, pay, sign in)
    NOT_FOUND = "not_found"        # the app does not offer it (on this platform)
    OUT_OF_SCOPE = "out_of_scope"  # needs a signed-in account: never walked
    REMOVED = "removed"            # dropped (duplicate, wrong); kept for the record

    @property
    def walkable(self) -> bool:
        return self is Status.PROPOSED

    @property
    def live(self) -> bool:
        return self is not Status.REMOVED


class Origin(StrEnum):
    RESEARCH = "research"   # found in public information
    EXPLORER = "explorer"   # found in the app itself


class Stopped(StrEnum):
    """Why a walk ended without reaching the journey's result: one of a fixed set, so a
    run's stops can be counted and each traced to a cause. "other" is kept for what none
    of them fits, and comes with a note (`Journey.stop_note`) saying what it was."""

    SIGN_IN = "sign_in"            # the next step needs an account
    PAYMENT = "payment"            # the next step costs money
    PUBLISHING = "publishing"      # the next step publishes, sends or contacts someone
    GUARD = "guard"                # the safety guard refused the way forward
    LEFT_APP = "left_app"          # another app or a system picker took over
    MISSING_DATA = "missing_data"  # it needs something the phone does not have (location...)
    PRECONDITION = "precondition"  # a condition it needs does not hold (a region, a setting)
    NOT_OFFERED = "not_offered"    # the feature was not found: the app does not have it
    STUCK = "stuck"                # no progress: every way tried led nowhere
    OUT_OF_MOVES = "out_of_moves"  # the move budget ran out
    APP_ERROR = "app_error"        # the app showed an error, froze or closed
    INTERRUPTED = "interrupted"    # the run was stopped or failed mid-walk
    OTHER = "other"                # none of these: the note says what


# how a journey's `check` begins when the second look could not be made at all (the
# plan's limit, an error): nothing was said about the walk, so it is walked again
NO_SECOND_LOOK = "not checked: "


class Checked(StrEnum):
    """What the code found when it opened a cited page and looked for the quote."""

    NOT_CHECKED = ""
    FOUND = "found"                # the page loads and the quote is on it
    NOT_FOUND = "not_found"        # the page loads; the quote is not on it
    UNREACHABLE = "unreachable"    # the page could not be read
    BLOCKED = "blocked"            # on a host research never reads (source code): not opened


@dataclass(frozen=True, slots=True)
class Evidence:
    """Why we believe users do this: where it was seen, and the words that say so."""

    note: str
    source: str = ""               # the page's address
    quote: str = ""                # the words on that page that support the journey
    page_date: str = ""            # when the page says it was written or updated, if known
    platform: str = ""             # which app the page is about: android, ios, both, web
    checked: Checked = Checked.NOT_CHECKED

    def with_checked(self, checked: Checked) -> "Evidence":
        return replace(self, checked=checked)


# What a journey can depend on, beyond the app itself. Data, never a branch in the code:
# "platform" is a condition like the others, read by whoever walks the journey.
CONDITION_KINDS = ("region", "account_type", "feature_flag", "hardware", "paid_tier",
                   "platform")


@dataclass(frozen=True, slots=True)
class Condition:
    """One thing a journey is only available under, as a source said it: a region or
    language, a kind of account, a feature flag or experimental setting, a piece of
    hardware, a paid tier, a platform."""

    kind: str            # one of CONDITION_KINDS
    detail: str          # in plain words ("only in regions with bike share")

    def describe(self) -> str:
        return f"{self.kind}: {self.detail}"


@dataclass(frozen=True, slots=True)
class Shot:
    """One screenshot of a journey's walk."""

    seq: int
    file: str            # path relative to the run folder
    screen: str          # what the screen is, in a few words
    action: str          # what the agent did next
    note: str = ""
    thumb: str = ""      # a small copy for strips, relative to the run folder ("" = none)


@dataclass(frozen=True, slots=True)
class Journey:
    id: str
    name: str
    goal: str                              # the user problem this solves
    steps: tuple[str, ...]                 # how a user gets it done, in plain words
    importance: float                      # 0..1: how central it is to the product
    origin: Origin
    status: Status = Status.PROPOSED
    needs_account: bool = False
    evidence: tuple[Evidence, ...] = ()
    shots: tuple[Shot, ...] = ()
    outcome: str = ""                      # what happened when it was walked
    run_id: str = ""                       # the run its shots belong to
    updated_at: str = ""
    done_when: str = ""                    # what the user sees when it is done
    seen_by: tuple[str, ...] = ()          # the searches that found it ("r1:purpose", ...)
    stopped_by: str = ""                   # a Stopped value, when the walk did not finish
    stop_note: str = ""                    # what exactly stopped it, in a sentence
    check: str = ""                        # what the second look said about "completed"
    needs_first: str = ""                  # what has to be set or true before the steps work
    app_note: str = ""                     # what the walk saw in the app that differed
    conditions: tuple[Condition, ...] = ()  # what it is only available under (region...)
    entry_point: str = ""                  # where in the app it probably starts (a guess)

    @property
    def checked_in_app(self) -> bool:
        """The walk corrected it from what the app showed, or walked it to its result."""
        return bool(self.app_note) or self.status is Status.COMPLETED

    @property
    def labels_are_hints(self) -> bool:
        """The names of buttons and screens in it are research's guesses, not yet seen in
        the app."""
        return self.origin is Origin.RESEARCH and not self.checked_in_app

    def with_(self, **changes: Any) -> Self:
        return replace(self, **changes)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Self:
        return cls(
            id=raw["id"],
            name=raw["name"],
            goal=raw.get("goal", ""),
            steps=tuple(raw.get("steps", ())),
            importance=clamp01(raw.get("importance", 0.0)),
            origin=Origin(raw.get("origin", Origin.RESEARCH)),
            status=Status(raw.get("status", Status.PROPOSED)),
            needs_account=bool(raw.get("needs_account", False)),
            evidence=tuple(_evidence(e) for e in raw.get("evidence", ())),
            shots=tuple(_shot(s) for s in raw.get("shots", ())),
            outcome=raw.get("outcome", ""),
            run_id=raw.get("run_id", ""),
            updated_at=raw.get("updated_at", ""),
            done_when=raw.get("done_when", ""),
            seen_by=tuple(raw.get("seen_by", ())),
            stopped_by=raw.get("stopped_by", ""),
            stop_note=raw.get("stop_note", ""),
            check=raw.get("check", ""),
            needs_first=raw.get("needs_first", ""),
            app_note=raw.get("app_note", ""),
            conditions=conditions_of(raw.get("conditions", ())),
            entry_point=raw.get("entry_point", ""),
        )


@dataclass(frozen=True, slots=True)
class Event:
    """One change to the book, as shown in the live feed."""

    seq: int
    at: str
    actor: str             # "research", "explorer", "consolidate"
    kind: str              # "added", "updated", "removed", "status", "shot", "phase"
    journey_id: str
    summary: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_SHOT_FIELDS = frozenset(f.name for f in fields(Shot))


def _shot(raw: dict[str, Any]) -> Shot:
    """A saved screenshot entry; a field a newer journey added (`variants`...) is left out."""
    return Shot(**{k: v for k, v in raw.items() if k in _SHOT_FIELDS})


def _evidence(raw: dict[str, Any]) -> Evidence:
    return Evidence(note=raw.get("note", ""), source=raw.get("source", ""),
                    quote=raw.get("quote", ""), page_date=raw.get("page_date", ""),
                    platform=raw.get("platform", ""), checked=Checked(raw.get("checked", "")))


def conditions_of(raw: Any) -> tuple[Condition, ...]:
    """Saved conditions; an entry of an unknown kind or without words is left out."""
    if not isinstance(raw, list | tuple):
        return ()
    return tuple(Condition(c["kind"], c["detail"]) for c in raw
                 if isinstance(c, dict) and c.get("kind") in CONDITION_KINDS
                 and isinstance(c.get("detail"), str) and c["detail"].strip())


_SLUG = re.compile(r"[^a-z0-9]+")


def slugify(name: str, limit: int = 48) -> str:
    slug = _SLUG.sub("-", name.lower()).strip("-")
    return slug[:limit].rstrip("-") or "journey"


def name_key(name: str) -> str:
    """Two names with the same key are the same journey (case, spacing, punctuation, and
    "&" for "and")."""
    return _SLUG.sub(" ", name.lower().replace("&", " and ")).strip()


def clamp01(value: Any) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0
