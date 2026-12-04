"""The book: the journey list of one app on one platform, and the only way to change it.

Every change goes through a method here, returns an `Event`, and is handed to a sink (the
store), so the saved file and the live views always match what the agents did. Rules that
keep the list trustworthy live here, not in prompts:

- adding a journey that is already listed (same name) updates it instead; adding one
  that was removed changes nothing (it is not "new", and the removal's reason stands)
- a journey that needs an account is out of scope: listed, never walked; an update brings
  it back only when its reason is about accounts or signing in (`_described`)
- nothing is deleted: a removal marks the journey and keeps the reason
- a journey that was walked to its result cannot be removed
- "completed" is a claim until a second look confirms it; unconfirmed, it is "unverified"
- every search that finds a journey is recorded on it, so "how many independent searches
  found this" is a count, not an opinion
"""

import re
from collections.abc import Callable, Collection, Iterable
from dataclasses import replace
from datetime import UTC, datetime
from threading import RLock
from typing import Any

from journey.book.model import (
    NO_SECOND_LOOK,
    Checked,
    Event,
    Evidence,
    Journey,
    Origin,
    Shot,
    Status,
    Stopped,
    name_key,
    slugify,
)
from journey.book.ops import MAX_EVIDENCE, JourneyOp
from journey.errors import ConfigError

# the fields that say what a journey is and whether it is in scope
NOTE_MAX = 300               # characters of a stop note that are kept
DESCRIBES = frozenset({"name", "goal", "entry_point", "steps", "done_when", "needs_first",
                       "conditions", "needs_account"})
# a reason that is about accounts or signing in ("can be done without an account")
ABOUT_ACCOUNTS = re.compile(
    r"(?i)\baccount|\b(?:sign|log)(?:ed|ing|ged|ging)?[ -]?(?:in|on|out|up)\b")

Clock = Callable[[], datetime]
Sink = Callable[["Book", Event], None]


def utc_now() -> datetime:
    return datetime.now(UTC)


def check_ids(listed: Iterable[str], wanted: Iterable[str], app_id: str) -> None:
    """Every id in `wanted` is one of `listed`; otherwise say which are not, and where the
    ids are shown. Every command that takes `--journey` checks the same way."""
    unknown = sorted(set(wanted) - set(listed))
    if unknown:
        raise ConfigError(f"unknown journeys: {', '.join(unknown)}. `journey status {app_id}` "
                          "shows each journey's id")


class Book:
    def __init__(self, app_id: str, platform: str, journeys: Iterable[Journey] = (),
                 seq: int = 0, phase: str = "", phase_detail: str = "",
                 clock: Clock = utc_now, sink: Sink | None = None) -> None:
        self.app_id = app_id
        self.platform = platform
        self.phase = phase
        self.phase_detail = phase_detail
        self._journeys: dict[str, Journey] = {j.id: j for j in journeys}
        self._seq = seq
        self._clock = clock
        self._sink = sink
        self._lock = RLock()

    # ---- reading -------------------------------------------------------------------
    @property
    def journeys(self) -> list[Journey]:
        """Live journeys, most important first."""
        with self._lock:
            live = [j for j in self._journeys.values() if j.status.live]
        return sorted(live, key=lambda j: (-j.importance, j.name))

    @property
    def removed(self) -> list[Journey]:
        with self._lock:
            return [j for j in self._journeys.values() if not j.status.live]

    @property
    def seq(self) -> int:
        return self._seq

    def get(self, journey_id: str) -> Journey | None:
        return self._journeys.get(journey_id)

    def next_to_walk(self, only: Collection[str] = ()) -> Journey | None:
        """The most important journey not yet walked; `only`: among these ids alone."""
        return next((j for j in self.journeys if j.status.walkable and not j.needs_account
                     and (not only or j.id in only)), None)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for j in self.journeys:
            out[j.status.value] = out.get(j.status.value, 0) + 1
        return out

    # ---- changing ------------------------------------------------------------------
    def apply(self, op: JourneyOp, actor: str, origin: Origin,
              sighting: str = "") -> Event | None:
        """Apply one agent-requested change. None when it changes nothing or is not allowed.
        `sighting` names the search that asked for it ("r1:purpose"); it is recorded on the
        journey it added or found again."""
        from_app = origin is Origin.EXPLORER
        with self._lock:
            if op.op == "add":
                same = self._by_name(op.name)
                if same is not None:
                    return self._update(same, op, actor, sighting, from_app)
                if self._by_name(op.name, removed=True) is not None:
                    return None
                return self._add(op, actor, origin, sighting)
            target = self._journeys.get(op.id) or self._by_name(op.id)
            if target is None or not target.status.live:
                return None
            return self._remove(target, op, actor, from_app) if op.op == "remove" \
                else self._update(target, op, actor, sighting, from_app)

    def mark_seen(self, journey_id: str, sighting: str) -> bool:
        """Record that a search found evidence for a journey that was already listed."""
        with self._lock:
            j = self._journeys.get(journey_id)
            if j is None or not sighting or sighting in j.seen_by:
                return False
            self._put(j.with_(seen_by=(*j.seen_by, sighting)))
            self._emit("research", "seen", journey_id, j.name, {"by": sighting})
            return True

    def absorb(self, keep_id: str, gone_id: str) -> bool:
        """`gone_id` turned out to be the same journey as `keep_id`: the kept one takes over
        its sightings and its sources, so merging duplicates loses no evidence."""
        with self._lock:
            keep, gone = self._journeys.get(keep_id), self._journeys.get(gone_id)
            if keep is None or gone is None or keep_id == gone_id:
                return False
            seen = (*keep.seen_by, *(s for s in gone.seen_by if s not in keep.seen_by))
            self._put(keep.with_(seen_by=seen,
                                 evidence=_merge_evidence(keep.evidence, gone.evidence)))
            return True

    def set_checks(self, journey_id: str, results: dict[tuple[str, str], Checked],
                   actor: str) -> Event | None:
        """Record what the code found when it opened each cited page and looked for the
        quote, by (page address, quote): one page cited for two quotes has two verdicts."""
        with self._lock:
            j = self._journeys.get(journey_id)
            if j is None:
                return None
            evidence = tuple(e.with_checked(results[e.source, e.quote])
                             if (e.source, e.quote) in results else e for e in j.evidence)
            if evidence == j.evidence:
                return None
            self._put(j.with_(evidence=evidence))
            found = sum(1 for e in evidence if e.checked is Checked.FOUND)
            return self._emit(actor, "sources", journey_id, j.name,
                              {"found": found, "cited": len(evidence)})

    def fix_quote(self, journey_id: str, source: str, quote: str, new_quote: str | None,
                  checked: Checked, actor: str) -> Event | None:
        """A quote the code did not find on its page, put right: replaced by `new_quote`
        with the code's verdict on it (`checked`), or, when `new_quote` is None, the
        citation dropped. Only the research that cited it does this; the page was read by
        code, not by the model."""
        with self._lock:
            j = self._journeys.get(journey_id)
            if j is None:
                return None
            old = next((e for e in j.evidence if e.source == source and e.quote == quote),
                       None)
            if old is None:
                return None
            if new_quote is None:
                evidence = tuple(e for e in j.evidence if e is not old)
            else:
                fixed = replace(old, quote=new_quote, checked=checked)
                evidence = tuple(fixed if e is old else e for e in j.evidence)
            self._put(j.with_(evidence=evidence))
            found = sum(1 for e in evidence if e.checked is Checked.FOUND)
            return self._emit(actor, "sources", journey_id, j.name,
                              {"found": found, "cited": len(evidence), "source": source,
                               "quote": "dropped" if new_quote is None else "fixed"})

    def set_verdict(self, journey_id: str, confirmed: bool, reason: str,
                    actor: str) -> Event | None:
        """The second look at a journey the agent called completed."""
        with self._lock:
            j = self._journeys.get(journey_id)
            if j is None or j.status not in (Status.COMPLETED, Status.UNVERIFIED):
                return None
            status = Status.COMPLETED if confirmed else Status.UNVERIFIED
            self._put(j.with_(status=status, check=reason))
            return self._emit(actor, "status", journey_id, f"{j.name}: {status.value}",
                              {"status": status.value, "outcome": reason, "check": True})

    def set_status(self, journey_id: str, status: Status, outcome: str, actor: str,
                   run_id: str = "", stopped_by: str = "", stop_note: str = "") -> Event | None:
        """How a walk stands or ended. A walk that stopped short says why: `stopped_by`, a
        `Stopped` value, and `stop_note`, a sentence on what exactly it was."""
        with self._lock:
            j = self._journeys.get(journey_id)
            if j is None or (j.status is status and j.outcome == outcome):
                return None
            self._put(j.with_(status=status, outcome=outcome, run_id=run_id or j.run_id,
                              stopped_by=stopped_by, stop_note=stop_note[:NOTE_MAX]))
            return self._emit(actor, "status", journey_id, f"{j.name}: {status.value}",
                              {"status": status.value, "outcome": outcome,
                               "stopped_by": stopped_by, "stop_note": stop_note[:NOTE_MAX]})

    def start_walk(self, journey_id: str, run_id: str, actor: str) -> Event | None:
        """The explorer starts on a journey: a new walk means a new strip of screenshots."""
        with self._lock:
            j = self._journeys.get(journey_id)
            if j is None:
                return None
            self._put(j.with_(status=Status.WALKING, outcome="", shots=(), run_id=run_id,
                              stopped_by="", stop_note="", check=""))
            return self._emit(actor, "status", journey_id, f"{j.name}: walking",
                              {"status": Status.WALKING.value})

    def add_shot(self, journey_id: str, file: str, screen: str, action: str, note: str,
                 actor: str, thumb: str = "") -> Event | None:
        with self._lock:
            j = self._journeys.get(journey_id)
            if j is None:
                return None
            shot = Shot(seq=len(j.shots) + 1, file=file, screen=screen, action=action,
                        note=note, thumb=thumb)
            self._put(j.with_(shots=(*j.shots, shot)))
            return self._emit(actor, "shot", journey_id, f"{j.name}: {screen}", {"file": file})

    def reset_walks(self, actor: str, everything: bool = False,
                    only: Collection[str] = ()) -> int:
        """Put journeys back in the queue: those a run did not get to the end of (left
        mid-walk by a run that died, interrupted by `journey stop` or by failures, or whose
        second look could not be made), or (`everything`) every journey that was walked
        before; `only`: of these ids alone. Returns how many."""
        again = {Status.WALKING} | ({Status.COMPLETED, Status.UNVERIFIED, Status.PARTIAL,
                                     Status.BLOCKED, Status.NOT_FOUND} if everything else set())
        with self._lock:
            stale = [j for j in self._journeys.values()
                     if (j.status in again or not_finished(j)) and (not only or j.id in only)]
            for j in stale:
                back = Status.OUT_OF_SCOPE if j.needs_account else Status.PROPOSED
                # a journey to walk again keeps what it learned (steps, app notes) but not
                # the screenshots and verdicts of the walk it is being taken back from
                cleared: dict[str, Any] = {"shots": (), "run_id": ""} if everything else {}
                self._put(j.with_(status=back, stopped_by="", stop_note="", check="", **cleared,
                                  outcome="needs a signed-in account" if j.needs_account else ""))
                self._emit(actor, "status", j.id, f"{j.name}: {back.value}",
                           {"status": back.value})
            return len(stale)

    def set_phase(self, phase: str, detail: str = "", actor: str = "journey") -> Event:
        with self._lock:
            self.phase, self.phase_detail = phase, detail
            return self._emit(actor, "phase", "", f"{phase}: {detail}" if detail else phase)

    # ---- the rules -----------------------------------------------------------------
    def _add(self, op: JourneyOp, actor: str, origin: Origin, sighting: str = "") -> Event:
        account = bool(op.needs_account)
        journey = Journey(
            id=self._free_id(op.name), name=op.name, goal=op.goal, steps=op.steps,
            done_when=op.done_when, seen_by=(sighting,) if sighting else (),
            needs_first=op.needs_first, entry_point=op.entry_point,
            conditions=op.conditions,
            importance=op.importance if op.importance is not None else 0.3,
            origin=origin, needs_account=account,
            status=Status.OUT_OF_SCOPE if account else Status.PROPOSED,
            evidence=op.evidence[:MAX_EVIDENCE],
            outcome="needs a signed-in account" if account else "",
        )
        self._put(journey)
        return self._emit(actor, "added", journey.id, journey.name,
                          {"importance": journey.importance, "origin": origin.value})

    def _update(self, j: Journey, op: JourneyOp, actor: str, sighting: str = "",
                from_app: bool = False) -> Event | None:
        changes: dict[str, Any] = {}
        if sighting and sighting not in j.seen_by:
            changes["seen_by"] = (*j.seen_by, sighting)
        # What the walk saw in the app outranks what a web page says. Once the explorer has
        # corrected a journey, or walked it to its result, research may still add sources,
        # sightings and importance, but it may not reword it or change its scope.
        if from_app or not j.checked_in_app:
            changes |= self._described(j, op)
            if from_app and changes.keys() & DESCRIBES and op.reason:
                changes["app_note"] = op.reason
        # 0 is the blank a required field gets filled with, not a ranking (see `_described`)
        if op.importance and abs(op.importance - j.importance) >= 0.01:
            changes["importance"] = op.importance
        merged = _merge_evidence(j.evidence, op.evidence)
        if merged != j.evidence:
            changes["evidence"] = merged
        if not changes:
            return None
        self._put(j.with_(**changes))
        fields = sorted(changes)
        return self._emit(actor, "updated", j.id, f"{changes.get('name', j.name)}",
                          {"fields": fields, "reason": op.reason})

    def _described(self, j: Journey, op: JourneyOp) -> dict[str, Any]:
        """The changes `op` asks for in how the journey is described and scoped.

        The reply schema makes every field required, so a model updating one thing still
        sends `needs_account: false` and `importance: 0`. Read safely:
        - needs_account true always moves a journey out of scope (the cautious direction)
        - needs_account false brings an account-only journey back only when the op's reason
          speaks of accounts or signing in: that is a change meant, not a blank filled in
        - importance 0 in an update changes nothing (`_update`)"""
        changes: dict[str, Any] = {}
        if op.op == "update" and op.name and name_key(op.name) != name_key(j.name) \
                and self._by_name(op.name) is None:
            changes["name"] = op.name
        for name in ("goal", "entry_point", "steps", "done_when", "needs_first", "conditions"):
            asked = getattr(op, name)
            if asked and asked != getattr(j, name):
                changes[name] = asked
        if op.needs_account is True and not j.needs_account:
            changes["needs_account"] = True
            if j.status in (Status.PROPOSED, Status.WALKING):
                changes |= {"status": Status.OUT_OF_SCOPE, "outcome": "needs a signed-in account"}
        elif op.needs_account is False and j.needs_account and ABOUT_ACCOUNTS.search(op.reason):
            changes["needs_account"] = False
            if j.status is Status.OUT_OF_SCOPE:
                changes |= {"status": Status.PROPOSED, "outcome": ""}
        return changes

    def _remove(self, j: Journey, op: JourneyOp, actor: str,
                from_app: bool = False) -> Event | None:
        if j.status is Status.COMPLETED or (j.app_note and not from_app):
            return None                      # the walk saw it in the app: it exists
        self._put(j.with_(status=Status.REMOVED, outcome=op.reason or "removed"))
        return self._emit(actor, "removed", j.id, j.name, {"reason": op.reason})

    # ---- plumbing ------------------------------------------------------------------
    def _by_name(self, name: str, removed: bool = False) -> Journey | None:
        key = name_key(name)
        return next((j for j in self._journeys.values()
                     if j.status.live is not removed and name_key(j.name) == key), None)

    def _free_id(self, name: str) -> str:
        base = slugify(name)
        ident, n = base, 2
        while ident in self._journeys:
            ident, n = f"{base}-{n}", n + 1
        return ident

    def _put(self, journey: Journey) -> None:
        self._journeys[journey.id] = journey.with_(updated_at=self._stamp())

    def _stamp(self) -> str:
        return self._clock().strftime("%Y-%m-%dT%H:%M:%SZ")

    def _emit(self, actor: str, kind: str, journey_id: str, summary: str,
              data: dict[str, Any] | None = None) -> Event:
        self._seq += 1
        event = Event(self._seq, self._stamp(), actor, kind, journey_id, summary, data or {})
        if self._sink is not None:
            self._sink(self, event)
        return event

    # ---- (de)serialising -------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema": 1, "app": self.app_id, "platform": self.platform,
                "phase": self.phase, "phase_detail": self.phase_detail,
                "seq": self._seq, "updated_at": self._stamp(), "counts": self.counts(),
                "journeys": [j.to_dict() for j in self.journeys + self.removed],
            }

    @classmethod
    def from_dict(cls, raw: dict[str, Any], clock: Clock = utc_now,
                  sink: Sink | None = None) -> "Book":
        return cls(raw["app"], raw["platform"],
                   [Journey.from_dict(j) for j in raw.get("journeys", ())],
                   seq=int(raw.get("seq", 0)), phase=raw.get("phase", ""),
                   phase_detail=raw.get("phase_detail", ""), clock=clock, sink=sink)


def not_finished(j: Journey) -> bool:
    """A walk the run did not get to the end of: interrupted (`journey stop`, or the model
    or the phone failing again and again), or said to be completed with no second look
    made (the plan's limit, an error). Run again, it is walked again."""
    return ((j.status is Status.PARTIAL and j.stopped_by == Stopped.INTERRUPTED)
            or (j.status is Status.UNVERIFIED and j.check.startswith(NO_SECOND_LOOK)))


def _merge_evidence(old: tuple[Evidence, ...], new: tuple[Evidence, ...]) -> tuple[Evidence, ...]:
    """Add pages not cited yet; a page cited before without a quote takes the new quote."""
    by_source = {e.source: e for e in new if e.source}
    kept = tuple(by_source[e.source] if not e.quote and by_source.get(e.source, e).quote else e
                 for e in old)
    seen = {e.source for e in kept}
    extra = tuple(e for e in new if e.source and e.source not in seen)
    return (kept + extra)[:MAX_EVIDENCE]
