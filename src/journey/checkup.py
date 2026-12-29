"""What one check of an app will do, and about what it will cost: worked out before
anything starts, from the journey list and nothing else. `journey check` shows it, asks,
and then does it.

Takes in:   the app's journey list as plain data, and how many tasks to check
Gives back: a `Plan`: look for tasks or not, which to walk, how many to judge, with the
            time and the cost as a range
Depends on: nothing
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from math import ceil, sqrt
from typing import Any

TASKS = 20                                   # how many of the most important, unless told

# What six apps on two platforms really took (Nov and Dec 2026), lowest and highest: the
# minutes and the dollars at API prices. Research is for an app, START for a walk (getting
# past the welcome screens before the first task), the rest is the average task of a run.
Range = tuple[float, float]
RESEARCH: tuple[Range, Range] = ((5, 40), (6, 32))
START: dict[str, tuple[Range, Range]] = {"android": ((1, 4), (0.3, 1.7)),
                                         "ios": ((1, 4), (0.5, 0.9))}
WALK: dict[str, tuple[Range, Range]] = {"android": ((0.8, 4.4), (0.28, 0.87)),
                                        "ios": ((1.7, 3.1), (0.41, 0.68))}
JUDGE: tuple[Range, Range] = ((1.2, 3.0), (0.20, 0.50))
# One task can take far more than the average, and few tasks do not even that out: how far
# single tasks spread around it (the standard deviation), added for n tasks as its root.
WALK_SPREAD, JUDGE_SPREAD = (1.5, 0.4), (0.8, 0.2)


@dataclass(frozen=True, slots=True)
class Plan:
    platform: str
    limit: int
    research: bool = False                   # no list yet, or one that was cut short
    tasks: tuple[str, ...] = ()              # the ids to check, most important first
    known: int = 0                           # how many could be walked signed out
    walk: tuple[str, ...] = ()               # of `tasks`, the ones still to walk
    judge: int = 0                           # of `tasks`, how many have something to judge

    @property
    def to_walk(self) -> int:
        """How many tasks will be walked, at most: a list not yet made may fill the limit."""
        return self.limit if self.research else len(self.walk)

    @property
    def to_judge(self) -> int:
        return self.limit if self.research else self.judge

    @property
    def idle(self) -> bool:
        """Nothing is left but to write the report."""
        return not (self.research or self.to_walk or self.to_judge)

    def _total(self, which: int) -> Range:
        parts = [(RESEARCH[which], int(self.research)),
                 (START[self.platform][which], int(self.to_walk > 0)),
                 (WALK[self.platform][which], self.to_walk), (JUDGE[which], self.to_judge)]
        spread = (WALK_SPREAD[which] * sqrt(self.to_walk)
                  + JUDGE_SPREAD[which] * sqrt(self.to_judge))
        return (sum(r[0] * n for r, n in parts), sum(r[1] * n for r, n in parts) + spread)

    @property
    def minutes(self) -> Range:
        return self._total(0)

    @property
    def dollars(self) -> Range:
        return self._total(1)


def eligible(book: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The tasks a signed-out walk may try, the most important first."""
    found = [j for j in (book or {}).get("journeys", [])
             if j.get("status") not in ("removed", "out_of_scope") and not j.get("needs_account")]
    return sorted(found, key=lambda j: -float(j.get("importance") or 0))


def plan(book: dict[str, Any] | None, platform: str, limit: int = TASKS, *,
         searched: bool = True,
         again: Callable[[dict[str, Any]], bool] = lambda journey: False,
         current: Collection[str] = ()) -> Plan:
    """`searched`: public pages were searched to the end (a search cut short is gone on
    with; one that found nothing is not made twice). `again`: a task already walked has to
    be walked once more (another version of the app, or the person asked). `current`: the
    ids whose results still stand."""
    listed = eligible(book)
    if book is None or not searched:
        return Plan(platform, limit, research=True)
    chosen = listed[:limit]
    walk = tuple(j["id"] for j in chosen
                 if j.get("status") in ("proposed", "walking") or again(j))
    judge = sum(j["id"] in walk or (j.get("status") == "completed" and j["id"] not in current)
                for j in chosen)
    return Plan(platform, limit, False, tuple(j["id"] for j in chosen), len(listed), walk, judge)


def lines(p: Plan, name: str) -> list[str]:
    """The plan in plain words, for the person who decides."""
    where = "an iPhone simulator" if p.platform == "ios" else "an Android emulator"
    out = [f"{name} on {'iPhone' if p.platform == 'ios' else 'Android'}:"]
    if p.research:
        out += ["  1. find the main things people do in it, from public pages",
                f"  2. walk the {p.limit} most important on {where}, signed out",
                "  3. check the screens", "  4. write the WCAG 2.1 AA report"]
    else:
        done = len(p.tasks) - len(p.walk)
        out.append(f"  tasks: {len(p.tasks)} of the {p.known} known that need no account")
        out.append(f"  walk: {len(p.walk)} on {where}, signed out" if p.walk
                   else "  walk: none, all were tried before")
        if p.walk and done:
            out[-1] += f" ({done} were tried before)"
        out.append(f"  check the screens: up to {p.judge} tasks" if p.judge
                   else "  check the screens: nothing changed since the last check")
        out.append("  write the WCAG 2.1 AA report")
    if p.idle:
        out.append("No phone and no model is needed.")
    else:
        (quick, slow), (cheap, dear) = p.minutes, p.dollars
        out += [f"Likely time: {_time(quick)} to {_time(slow)}. Likely use of the model: "
                f"${max(1, round(cheap))} to ${ceil(dear)} at API prices",
                "(on a Claude plan it counts toward the plan's limits instead). Other apps "
                "set these ranges; yours may differ."]
    return out


def _time(minutes: float) -> str:
    return (f"{max(1, round(minutes))} minutes" if minutes < 90
            else f"{minutes / 60:.1f}".removesuffix(".0") + " hours")
