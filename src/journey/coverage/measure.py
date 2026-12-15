"""How much of the app the explorer covered, against the source map.

- A screen is *reached* when the referee saw it showing at any step. Android names the
  activity and fragments in front; a screen it does not name (a Compose destination, a
  Flutter route) is seen by its own words instead: words only it draws are on screen
  (journey.coverage.text). Screens seen that way are listed apart, so a report can tell
  the two kinds of evidence apart.
- A path A -> B is *covered* when B came on screen right after an action taken while A was
  showing, or when B appeared inside A (A hosts B: an activity and its fragment). Reopening
  the app starts over: the screen it opens on was not reached from the one before. Only a
  screen the phone named hosts another; screens seen only by their words do not.

An app walked in more than one run is covered by all of them together (`measure_walks`): a
screen any of its walks reached is reached, and so is a path. Each walk starts over, so no
path runs from the end of one walk into the start of the next.

Only in-scope screens and paths count (as mobile-screen-graph sets them): sign-in-only,
internal and unlinked ones are left out of both the top and the bottom of each fraction. Screens the
explorer reached that the source reader does not know (a screen built in a way it cannot
read) are listed, not counted.
"""

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

from journey.coverage.text import WordReader, saved_foreground, saved_words
from journey.source import Scope, SourceMap


class Seen(NamedTuple):
    """What the referee saw at one step."""

    showing: tuple[str, ...]     # code screens in front, outermost first
    fresh_start: bool = False    # the app had just been (re)opened: nothing led here
    by_text: tuple[str, ...] = ()   # screens whose own words were on screen


def seen_from_steps(steps: Iterable[Mapping[str, Any]], source: SourceMap | None = None,
                    run_root: Path | None = None) -> list[Seen]:
    """What the referee saw at each step of one walk. Given the source map and the run's
    folder, a step whose saved screen (`tree`) shows a screen's own words sees that screen
    too; only while the app is in front (journey.coverage.text). Android tells that by
    naming one of the app's screens. iOS names none: there the app is the one most often in
    front during the walk, and a step counts only while that app is in front."""
    steps = list(steps)
    words = WordReader(source) if source is not None else None
    reading = words is not None and bool(words.own) and run_root is not None
    home = _home(steps, run_root) if reading and run_root is not None \
        and not any(s.get("showing") for s in steps) else ""
    seen = []
    for s in steps:
        showing = tuple(s.get("showing", ()))
        by_text: tuple[str, ...] = ()
        if reading and words is not None and run_root is not None and s.get("tree"):
            tree = run_root / s["tree"]
            if showing or (home and saved_foreground(tree) == home):
                by_text = words.seen(saved_words(tree))
        # `reopened` since steps tell it apart from a start from the snapshot; before, every
        # reopening was written as `fresh_start`
        seen.append(Seen(showing, bool(s.get("reopened", s.get("fresh_start"))), by_text))
    return seen


def _home(steps: Sequence[Mapping[str, Any]], run_root: Path) -> str:
    """The app most often in front in one walk's saved looks ("" if none was saved)."""
    fronts = Counter(saved_foreground(run_root / s["tree"]) for s in steps if s.get("tree"))
    fronts.pop("", None)
    return fronts.most_common(1)[0][0] if fronts else ""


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
    reached_by_text: list[str] = field(default_factory=list)   # in-scope, seen by their text
    walks: int = 1                # how many walks this is of, all together

    @property
    def screen_share(self) -> float:
        return self.screens_reached / self.screens_in_scope if self.screens_in_scope else 0.0

    @property
    def path_share(self) -> float:
        return self.paths_covered / self.paths_in_scope if self.paths_in_scope else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "screen_share": round(self.screen_share, 4),
                "path_share": round(self.path_share, 4)}


def measure_walks(source: SourceMap, walks: Sequence[Iterable[Seen]]) -> Coverage:
    """Coverage of several walks of the same app, all together: what any of them reached.
    `walks`: what the referee saw at each step of each walk, in order. A walk that saw
    nothing still counts as a walk."""
    coverage = measure(source, _one_after_another(walks))
    coverage.walks = len(walks)
    return coverage


def _one_after_another(walks: Iterable[Iterable[Seen]]) -> Iterator[Seen]:
    for walk in walks:
        for position, seen in enumerate(walk):
            # every walk starts the app afresh: nothing in the walk before led to its start
            yield seen._replace(fresh_start=True) if position == 0 else seen


def measure(source: SourceMap, steps: Iterable[Seen]) -> Coverage:
    """`steps`: what the referee saw at each step, in order (one walk)."""
    in_scope = {s.name for s in source.screens if s.scope is Scope.IN}
    known = {s.name: s.scope for s in source.screens}
    paths = {(p.src, p.dst) for p in source.paths if p.scope is Scope.IN}
    seen: set[str] = set()
    by_words: set[str] = set()
    covered: set[tuple[str, str]] = set()
    before: set[str] = set()
    for named, fresh_start, by_text in steps:
        # a destination seen by its text sits inside the activity that hosts it
        showing = named + tuple(n for n in by_text if n not in named)
        by_words |= set(by_text) - set(named)
        if fresh_start:
            before = set()               # reopening the app is not a path from the last screen
        now = set(showing)
        for position, new in enumerate(showing):
            if new in before:
                continue
            # from a screen that was showing before the action, or from a screen that hosts
            # the new one (`showing` lists the outermost screen first). Only a screen the
            # phone itself named hosts another: two screens both seen only by their words
            # at one step say nothing of a way from one to the other
            hosts = {n for n in showing[:position] if n in named}
            origins = (before | hosts) - {new}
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
        unknown_reached=sorted(n for n in seen if n not in known),
        reached_by_text=sorted(by_words & set(reached)))
