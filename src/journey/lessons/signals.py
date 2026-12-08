"""What a run says about journey itself, as plain counted facts.

A lesson is only worth acting on if something real stands behind it. So before any model is
asked for an opinion, code reads the run's own records (the step log, the journey list, the
change log) and counts what happened: how often the guard refused, how many "done" claims
the second look could not confirm, how many researched journeys the app did not have, and
so on. These are the *signals*. A lesson must cite at least one of them, and the numbers in
it come from here, never from the model.
"""

import math
import statistics
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlsplit

LONG_WALK = 15               # a walk with this many screens was a long way round
SLOW_READ_S = 3.0            # a read of the screen this slow (median): about 1 s on a quiet
                             # computer, several when something else keeps it busy
MAX_EXAMPLES = 5


@dataclass(frozen=True, slots=True)
class Signal:
    id: str                              # stable name, e.g. "unverified_claims"
    fact: str                            # the fact in one sentence, with its numbers
    count: int
    total: int = 0                       # what the count is out of, when that means something
    examples: tuple[str, ...] = field(default=())

    @property
    def share(self) -> float:
        return self.count / self.total if self.total else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "share": round(self.share, 3)}

    def line(self) -> str:
        examples = f" Examples: {'; '.join(self.examples)}." if self.examples else ""
        return f"[{self.id}] {self.fact}{examples}"


def collect(book: Mapping[str, Any] | None, steps: Sequence[Mapping[str, Any]],
            events: Iterable[Mapping[str, Any]]) -> list[Signal]:
    """Every signal with something to report, most frequent first."""
    journeys = [j for j in (book or {}).get("journeys", []) if j.get("status") != "removed"]
    found = [*_from_steps(steps), *_from_journeys(journeys, list(events)),
             *_from_sources(journeys)]
    return sorted((s for s in found if s.count > 0), key=lambda s: -s.count)


def _top(values: Iterable[str]) -> tuple[str, ...]:
    counted = Counter(v for v in values if v).most_common(MAX_EXAMPLES)
    return tuple(f"{value} ({n}x)" if n > 1 else value for value, n in counted)


def _from_steps(steps: Sequence[Mapping[str, Any]]) -> list[Signal]:
    moves = len(steps)
    refused = [str(s.get("outcome", "")).removeprefix("refused by the guard: ")
               for s in steps if "refused by the guard" in s.get("outcome", "")]
    changed = [s for s in steps if "screen changed while" in s.get("outcome", "")]
    missed = [s for s in steps if s.get("prev_worked") == "no"]
    repeated = [s for s in steps if "changed nothing on this screen" in s.get("outcome", "")]
    before_first = next((i for i, s in enumerate(steps) if s.get("journey_id")), moves)
    # The walk already waits for a screen to come to rest before the model sees it, by
    # glancing again until two glances agree (journey_walker.explore.settle). A glance taken again
    # is that wait doing its job, not a problem. What is worth a lesson is a screen that was
    # still moving when the wait ran out: the model saw it, and acted on it, half drawn.
    unsettled = [s for s in steps if s.get("settled") is False]
    signals = [
        Signal("screen_still_changing", f"On {len(unsettled)} of {moves} moves the screen "
               "had not come to rest when the wait for it ran out, and the model was shown "
               "it while it was still changing.",
               len(unsettled), moves, _top(str(s.get("screen", ""))[:60] for s in unsettled)),
        Signal("guard_refusals", f"The guard refused {len(refused)} of {moves} moves.",
               len(refused), moves, _top(r[:90] for r in refused)),
        Signal("screen_changed", f"{len(changed)} of {moves} moves were held back because "
               "the screen changed while the model was deciding.", len(changed), moves,
               _top(str(s.get("screen", ""))[:60] for s in changed)),
        Signal("moves_that_missed", f"By the agent's own verdict, {len(missed)} of {moves} "
               "moves did not do what it intended.", len(missed), moves,
               _top(str(s.get("prev_note", ""))[:90] for s in missed)),
        Signal("taps_repeated", f"{len(repeated)} of {moves} moves pressed again a control "
               "whose press had changed nothing on that screen, and were held back.",
               len(repeated), moves, _top(str(s.get("screen", ""))[:60] for s in repeated)),
        Signal("setup_moves", f"{before_first} moves were spent before the first journey "
               "started (first-launch screens).", before_first if before_first > 6 else 0, moves),
    ]
    timed = [s for s in steps if s.get("total_s")]
    if timed:
        parts = {name: sum(float(s.get(key, 0)) for s in timed) / len(timed)
                 for name, key in (("reading the screen", "look_s"), ("the model", "seconds"),
                                   ("acting", "act_s"))}
        slowest = max(parts, key=lambda k: parts[k])
        total = sum(float(s["total_s"]) for s in timed) / len(timed)
        if total >= 15:
            signals.append(Signal(
                "slow_moves", f"A move took {total:.0f} s on average; most of it was "
                f"{slowest} ({parts[slowest]:.0f} s).", round(total), 0,
                tuple(f"{name}: {seconds:.1f} s" for name, seconds in parts.items())))
    signals += _slow_reads(steps)
    return signals


def _slow_reads(steps: Sequence[Mapping[str, Any]]) -> list[Signal]:
    """The phone slow to read its screen (its elements and a screenshot, timed one by one
    since that was recorded; older runs have no such times and give no signal). The cause
    is mostly the computer the phone runs on, not the app or the agent."""
    times = sorted(float(t) for s in steps for t in s.get("reads") or ())
    if not times:
        return []
    median = statistics.median(times)
    if median <= SLOW_READ_S:
        return []
    slowest = times[math.ceil(0.9 * len(times)) - 1]
    slow = sum(1 for t in times if t > SLOW_READ_S)
    return [Signal(
        "slow_screen_reads", f"Reading the phone's screen took {median:.1f} s a read "
        f"(median of {len(times)} reads; slowest 1 in 10: {slowest:.1f} s), where about "
        f"1 s is usual; {slow} reads took over {SLOW_READ_S:.0f} s, and the reads alone "
        f"took {sum(times) / 60:.0f} min of the run. Something else may be keeping the "
        "computer busy.", slow, len(times))]


def _from_journeys(journeys: Sequence[Mapping[str, Any]],
                   events: Sequence[Mapping[str, Any]]) -> list[Signal]:
    def named(items: Iterable[Mapping[str, Any]], detail: str = "") -> tuple[str, ...]:
        return tuple(f"{j['name']}: {j.get(detail, '')}"[:110] if detail else j["name"]
                     for j in list(items)[:MAX_EXAMPLES])

    def status(wanted: str) -> list[Mapping[str, Any]]:
        return [j for j in journeys if j.get("status") == wanted]

    walked = [j for j in journeys if j.get("status") in
              ("completed", "unverified", "partial", "blocked", "not_found")]
    researched = [j for j in walked if j.get("origin") == "research"]
    claimed = status("completed") + status("unverified")
    unverified = status("unverified")
    out_of_moves = [j for j in journeys if j.get("stopped_by") == "out_of_moves"]
    long_walks = [j for j in walked if len(j.get("shots", [])) >= LONG_WALK]
    absent = [j for j in researched if j.get("status") == "not_found"]
    in_app = [j for j in journeys if j.get("origin") == "explorer"]
    fixes = {e["journey_id"]: str((e.get("data") or {}).get("reason", "")) for e in events
             if e.get("actor") == "explorer" and e.get("kind") == "updated"}
    corrected = [j for j in researched if j["id"] in fixes]
    stopped = Counter(j["stopped_by"] for j in walked if j.get("stopped_by"))
    return [
        Signal("unverified_claims", f"The second look could not confirm {len(unverified)} of "
               f"{len(claimed)} journeys the agent called completed.", len(unverified),
               len(claimed), named(unverified, "check")),
        Signal("out_of_moves", f"{len(out_of_moves)} of {len(walked)} walked journeys ran "
               "out of moves.", len(out_of_moves), len(walked), named(out_of_moves)),
        Signal("long_walks", f"{len(long_walks)} journeys took {LONG_WALK} screens or more.",
               len(long_walks), len(walked),
               tuple(f"{j['name']} ({len(j.get('shots', []))} screens)"
                     for j in long_walks[:MAX_EXAMPLES])),
        Signal("research_corrected", f"The walk had to correct {len(corrected)} of "
               f"{len(researched)} researched journeys it walked.", len(corrected),
               len(researched), tuple(f"{j['name']}: {fixes[j['id']]}"[:130]
                                      for j in corrected[:MAX_EXAMPLES])),
        Signal("research_not_in_app", f"{len(absent)} of {len(researched)} researched "
               "journeys it walked are not in the app.", len(absent), len(researched),
               named(absent, "outcome")),
        Signal("found_only_in_app", f"{len(in_app)} journeys were found in the app that "
               "research had missed.", len(in_app), len(journeys), named(in_app)),
        Signal("stop_reasons", "Walks that stopped short: " + ", ".join(
            f"{reason} {n}" for reason, n in stopped.most_common()) + "."
            + (f" {stopped['other']} of them fitted none of the fixed reasons (other)."
               if stopped["other"] else ""),
            sum(stopped.values()), len(walked),
            # what "other" was, in the explorer's words: what a new reason would have to cover
            _top(str(j.get("stop_note") or j.get("outcome", ""))[:90]
                 for j in walked if j.get("stopped_by") == "other")),
    ]


def _from_sources(journeys: Sequence[Mapping[str, Any]]) -> list[Signal]:
    cited = [e for j in journeys for e in j.get("evidence", []) if e.get("checked")]
    # A source on a source-code host is never opened, so its quote was never looked for:
    # it counts as not opened, never as "not found", and not in what the opened are out of.
    opened = [e for e in cited if e["checked"] != "blocked"]
    def hosts(verdict: str) -> tuple[str, ...]:
        return _top(urlsplit(e.get("source", "")).hostname or ""
                    for e in cited if e["checked"] == verdict)

    missing = sum(1 for e in opened if e["checked"] == "not_found")
    unreachable = sum(1 for e in opened if e["checked"] == "unreachable")
    blocked = len(cited) - len(opened)
    unsupported = [j for j in journeys if j.get("origin") == "research" and j.get("evidence")
                   and any(e.get("checked") for e in j["evidence"])
                   and not any(e.get("checked") == "found" for e in j["evidence"])]
    return [
        Signal("quotes_not_found", f"{missing} of {len(opened)} checked quotes were not on "
               "the page they were cited from.", missing, len(opened), hosts("not_found")),
        Signal("pages_unreachable", f"{unreachable} of {len(opened)} cited pages journey "
               "opened could not be read.", unreachable, len(opened), hosts("unreachable")),
        Signal("sources_not_opened", f"{blocked} of {len(cited)} cited sources are on "
               "source-code hosts and were not opened, so their quotes were never checked.",
               blocked, len(cited), hosts("blocked")),
        Signal("journeys_without_support", f"{len(unsupported)} researched journeys have no "
               "source whose quote was found.", len(unsupported), len(journeys),
               tuple(j["name"] for j in unsupported[:MAX_EXAMPLES])),
    ]
