"""How right journey was, against an answer key a person wrote.

Everything else journey reports is measured against itself. This is the outside check: a
person goes through what journey found for one app and writes down the truth, in
`answer_key.json` next to the app's journey list:

- for each journey found: is it a real thing people do in this app (`real`)?
- for each journey the agent called completed: do its last screenshots really show the
  result (`shown`)? That is what the second look decided; the person decides it again.
- the real journeys journey did not find at all (`missed`)

`journey score APP --init` writes the key with every journey listed and nothing decided,
and adds journeys found later without touching what the person already wrote.
`journey score APP --fill` asks the open questions one at a time, so the key can be filled
without editing the file (`questions`, `answer`). Then `journey score APP` counts:

- precision: of the journeys judged, how many are real
- recall: of the real journeys (found and missed), how many were found
- the second look: how often it agreed with the person, and how it went wrong when it did
  not (a result called shown that is not, or the other way round)

Only what the person decided is counted. Anything still `null` is reported as left to
judge, never guessed. Journeys that need sign-in or were removed are listed for the
record but left out of the counts, as they are out of scope for a signed-out walk.

Takes in:   one app's journey list and the answer key a person wrote (`answer_key.json`)
Gives back: precision, recall and how often the second look agreed with the person, and
            what is still left to judge
Depends on: journey_core.book (its atomic file write) and journey_core.errors
"""

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from journey_core.book import write_json
from journey_core.errors import ConfigError

SCHEMA = 1
HOW_TO = ("Fill in every null. real: true if this is something people really do in the "
          "app, signed out. shown: for journeys the agent called completed, true if the "
          "last screenshots in the report show the result. missed: names of real "
          "journeys journey did not find. Journeys marked out_of_scope or removed are "
          "not counted.")
NOT_COUNTED = ("out_of_scope", "removed")
CLAIMED = ("completed", "unverified")


@dataclass(slots=True)
class Score:
    judged: int = 0                  # journeys found whose `real` is decided
    real: int = 0
    missed: int = 0
    to_judge: int = 0                # `real` or `shown` still null
    not_in_key: int = 0              # journeys on the list that the key does not have yet
    checks: int = 0                  # second looks the person also judged
    agreed: int = 0
    shown_but_rejected: int = 0      # the result was shown; the second look said no
    not_shown_but_confirmed: int = 0  # the result was not shown; the second look said yes
    not_real: list[str] = field(default_factory=list)
    missed_names: list[str] = field(default_factory=list)

    @property
    def precision(self) -> float | None:
        return self.real / self.judged if self.judged else None

    @property
    def recall(self) -> float | None:
        found_and_missed = self.real + self.missed
        return self.real / found_and_missed if found_and_missed else None

    @property
    def check_accuracy(self) -> float | None:
        return self.agreed / self.checks if self.checks else None

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "precision": self.precision, "recall": self.recall,
                "check_accuracy": self.check_accuracy}


def init_key(path: Path, book: dict[str, Any]) -> tuple[int, int]:
    """Write or extend the answer key from `book`. Returns (journeys listed, newly added).
    What a person already decided is never changed."""
    key = read_key(path) or {"schema": SCHEMA, "how_to": HOW_TO, "journeys": {}, "missed": []}
    entries: dict[str, Any] = key.setdefault("journeys", {})
    added = 0
    for j in book.get("journeys", []):
        if j.get("status") == "removed" and j["id"] not in entries:
            continue                         # nothing to judge: not counted
        entry = entries.get(j["id"])
        if entry is None:
            entry = entries[j["id"]] = {"name": j["name"], "real": None}
            added += 1
        entry["status"] = j.get("status", "")              # kept current, for the person
        if j.get("status") in CLAIMED:
            entry.setdefault("shown", None)
            # the walk a hand-filled "shown" is about: the journey's last walk, kept with
            # the answer; while nothing is decided it follows the newest walk. A decided
            # answer with no walk recorded is about an unknown walk: it gets none here,
            # so it stays unscored until it is asked again (`shown_of`)
            if entry.get("shown") is None:
                entry["shown_run"] = str(j.get("run_id") or "")
    write_json(path, key)
    return len(entries), added


def read_key(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise ConfigError(f"{path} is not valid JSON ({err}): fix the line it names") from err
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must hold one JSON object")
    return data


def add_missed(path: Path, name: str) -> None:
    """Add a real journey that journey did not find, as a person named it."""
    key = read_key(path)
    name = " ".join(name.split())
    if key is None or not name:
        return
    missed = key.setdefault("missed", [])
    if name not in missed:
        missed.append(name)
        write_json(path, key)


@dataclass(frozen=True, slots=True)
class Question:
    """One thing the answer key still leaves open."""

    journey_id: str
    name: str
    field: str                       # "real" or "shown"
    ask: str                         # the question, for a person
    run_id: str = ""                 # the walk whose screenshots "shown" is about


ASK = {"real": "Is this something people really do in the app, signed out?",
       "shown": "Do its last screenshots show the result?"}


def questions(key: dict[str, Any], book: dict[str, Any]) -> list[Question]:
    """Every answer still open (null), in the order of the key: for each journey that
    counts, first whether it is real, then (when it was called done) whether its result is
    shown. Nothing is asked about a journey that is out of scope or removed."""
    statuses = {j["id"]: j.get("status", "") for j in book.get("journeys", [])}
    runs = runs_of(book)
    out = []
    for journey_id, entry in key.get("journeys", {}).items():
        if statuses.get(journey_id, entry.get("status", "")) in NOT_COUNTED:
            continue
        status = statuses.get(journey_id, entry.get("status", ""))
        run = runs.get(journey_id, "")
        for name in ("real", "shown"):
            if name == "shown" and status not in CLAIMED:
                continue             # it no longer claims a result: nothing to look at
            given = answer_of(entry, name) if name == "real" else shown_of(entry, run)
            if name in entry and given is None:
                out.append(Question(journey_id, entry.get("name", journey_id), name,
                                    ASK[name], run))
    return out


def runs_of(book: dict[str, Any]) -> dict[str, str]:
    """The run each journey was last walked in."""
    return {j["id"]: str(j.get("run_id") or "") for j in book.get("journeys", [])}


def shown_of(entry: Mapping[str, Any], run_id: str) -> bool | None:
    """A person's "shown" answer, when it is about the walk `run_id`: an answer about an
    earlier walk of the journey says nothing about this one's screenshots (None: asked
    again). An answer given before answers named their walk is about no known walk."""
    return answer_of(entry, "shown") if entry.get("shown_run", "") == run_id else None


def answer(path: Path, question: Question, value: bool) -> None:
    """Write one answer a person gave into the key, at once, so stopping loses nothing."""
    key = read_key(path)
    if key is None or question.journey_id not in key.get("journeys", {}):
        raise ConfigError(f"{path} has no entry for {question.journey_id!r}")
    entry = key["journeys"][question.journey_id]
    entry[question.field] = value
    if question.field == "shown":
        entry["shown_run"] = question.run_id     # the walk whose screenshots were judged
    write_json(path, key)


NO_LOOK = "not checked"          # how the second look says it could not look at all


def second_looks(events: list[dict[str, Any]]) -> dict[str, bool | None]:
    """What the second look itself last decided for each journey, from the change log:
    True (confirmed), False (rejected), or None when it could not look at all (the plan's
    limit, an error), which is no decision. A person may have overruled it since; the
    score judges the check."""
    decided: dict[str, bool | None] = {}
    for e in events:
        data = e.get("data") or {}
        if e.get("actor") == "verifier" and e.get("kind") == "status" and data.get("check"):
            # the list marks the event as a second look ("check": true) and gives its
            # reason as the outcome; an older log gave the reason as the check itself
            said = data["check"] if isinstance(data["check"], str) else data.get("outcome", "")
            looked = not str(said).startswith(NO_LOOK)
            decided[str(e.get("journey_id"))] = (data.get("status") == "completed"
                                                 if looked else None)
    return decided


def answer_of(entry: Mapping[str, Any], field: str) -> bool | None:
    """A person's answer in the key: true, false, or None while it is not given. Only true
    and false are answers. Anything else typed there ("no", "", 0) is not read as one of
    them: it counts as not given, so it is asked for again and never scored by guess."""
    value = entry.get(field)
    return value if isinstance(value, bool) else None


def score(key: dict[str, Any], book: dict[str, Any],
          checks: Mapping[str, bool | None] | None = None) -> Score:
    """Count `book` against `key`. `checks`: the second look's own decisions (see
    `second_looks`); without them the journey's status stands for the decision. A journey
    the second look could not look at, or never looked at, is not counted for or against
    it; nor is a "shown" answer about another walk of the journey than its last."""
    statuses = {j["id"]: j.get("status", "") for j in book.get("journeys", [])}
    runs = runs_of(book)
    result = Score()
    for journey_id, entry in key.get("journeys", {}).items():
        status = statuses.get(journey_id, entry.get("status", ""))
        if status in NOT_COUNTED:
            continue
        real = answer_of(entry, "real")
        if real is None:
            result.to_judge += 1
        else:
            result.judged += 1
            result.real += real
            if not real:
                result.not_real.append(entry.get("name", journey_id))
        if status not in CLAIMED or "shown" not in entry:
            continue
        shown = shown_of(entry, runs.get(journey_id, ""))
        if shown is None:
            result.to_judge += 1
            continue
        # the check's own decision: none when it could not look, or never looked
        confirmed = checks.get(journey_id) if checks is not None else status == "completed"
        if confirmed is None:
            continue                 # the second look never looked: nothing to grade
        result.checks += 1
        if shown == confirmed:
            result.agreed += 1
        elif shown:
            result.shown_but_rejected += 1
        else:
            result.not_shown_but_confirmed += 1
    listed = key.get("journeys", {})
    result.not_in_key = sum(1 for journey_id, status in statuses.items()
                            if journey_id not in listed and status not in NOT_COUNTED)
    result.missed_names = [str(m) for m in key.get("missed", []) if str(m).strip()]
    result.missed = len(result.missed_names)
    return result


def lines(s: Score) -> list[str]:
    """The score in plain words, for the terminal."""
    def pct(x: float | None) -> str:
        return "not enough judged yet" if x is None else f"{x:.0%}"

    out = [f"precision: {pct(s.precision)} ({s.real} of {s.judged} journeys found are real)",
           f"recall:    {pct(s.recall)} ({s.real} found of {s.real + s.missed} real; "
           f"{s.missed} missed)",
           f"second look: {pct(s.check_accuracy)} agreed with the person ({s.agreed} of "
           f"{s.checks}; {s.shown_but_rejected} shown but rejected, "
           f"{s.not_shown_but_confirmed} not shown but confirmed)"]
    if s.not_real:
        out.append("  not real: " + "; ".join(s.not_real[:10]))
    if s.missed_names:
        out.append("  missed:   " + "; ".join(s.missed_names[:10]))
    if s.to_judge:
        out.append(f"{s.to_judge} answers still to fill in (null) in the answer key")
    if s.not_in_key:
        out.append(f"{s.not_in_key} journeys on the list are not in the answer key yet, so "
                   "they are not scored: `journey score APP --fill` adds and asks them")
    return out
