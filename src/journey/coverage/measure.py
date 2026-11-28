"""How much of the app the explorer covered, against the source map.

- A screen is *reached* when the referee saw it showing at any step.
- A path A -> B is *covered* when B came on screen right after an action taken while A was
  showing, or when B appeared inside A (A hosts B: an activity and its fragment). Reopening
  the app starts over: the screen it opens on was not reached from the one before.

Only in-scope screens and paths count (journey.source.scope): sign-in-only, internal and
unlinked ones are left out of both the top and the bottom of each fraction. Screens the
explorer reached that the source reader does not know (a screen built in a way it cannot
read) are listed, not counted.
"""

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, NamedTuple

from journey.source.model import Scope, SourceMap


class Seen(NamedTuple):
    """What the referee saw at one step."""

    showing: tuple[str, ...]     # code screens in front, outermost first
    fresh_start: bool = False    # the app had just been (re)opened: nothing led here


def seen_from_steps(steps: Iterable[Mapping[str, Any]]) -> list[Seen]:
    return [Seen(tuple(s.get("showing", ())), bool(s.get("fresh_start"))) for s in steps]


@dataclass(slots=True)
class Coverage:
    screens_in_scope: int = 0
    screens_reached: int = 0
    paths_in_scope: int = 0
    paths_covered: int = 0
    reached: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    covered_paths: list[str] = field(default_factory=list)
    out_of_scope_reached: list[str] = field(default_factory=list)
    unknown_reached: list[str] = field(default_factory=list)

    @property
    def screen_share(self) -> float:
        return self.screens_reached / self.screens_in_scope if self.screens_in_scope else 0.0

    @property
    def path_share(self) -> float:
        return self.paths_covered / self.paths_in_scope if self.paths_in_scope else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "screen_share": round(self.screen_share, 4),
                "path_share": round(self.path_share, 4)}


def measure(source: SourceMap, steps: Iterable[Seen]) -> Coverage:
    """`steps`: what the referee saw at each step, in order."""
    in_scope = {s.name for s in source.screens if s.scope is Scope.IN}
    known = {s.name: s.scope for s in source.screens}
    paths = {(p.src, p.dst) for p in source.paths if p.scope is Scope.IN}
    seen: set[str] = set()
    covered: set[tuple[str, str]] = set()
    before: set[str] = set()
    for showing, fresh_start in steps:
        if fresh_start:
            before = set()               # reopening the app is not a path from the last screen
        now = set(showing)
        for position, new in enumerate(showing):
            if new in before:
                continue
            # from a screen that was showing before the action, or from a screen that hosts
            # the new one (`showing` lists the outermost screen first)
            origins = (before | set(showing[:position])) - {new}
            covered |= {(old, new) for old in origins if (old, new) in paths}
        seen |= now
        before = now
    reached = sorted(seen & in_scope)
    return Coverage(
        screens_in_scope=len(in_scope), screens_reached=len(reached),
        paths_in_scope=len(paths), paths_covered=len(covered),
        reached=reached, missed=sorted(in_scope - seen),
        covered_paths=sorted(f"{a} -> {b}" for a, b in covered),
        out_of_scope_reached=sorted(n for n in seen if n in known and known[n] is not Scope.IN),
        unknown_reached=sorted(n for n in seen if n not in known))
