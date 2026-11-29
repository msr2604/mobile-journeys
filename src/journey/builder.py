"""The builder: run the modules a person picked, on the journeys they picked.

Every module judges the same kind of input (journey.module): one journey as it was
walked. The builder's whole job is to put that input together and hand it over:

1. Work out which walks the picked modules need. Most judge the light walk; some need a
   walk of their own (by ear, with the largest text, in dark mode, in another language).
   Such a walk is made after the light walk of the same journey, and is handed it: it may
   follow the light walk's moves instead of deciding them again.
2. Find each walk's saved material. A walk saves, for every move, the screenshot, the
   screen's elements and the control that was used, so a walk is made once and judged as
   often as wanted. A walk that is missing is made by the `Walker` the builder is given
   (journey.pipeline provides one that drives the phone); without one, the modules that
   need it answer "not checked".
3. Hand each picked module its walk and file its result, under the pick's name.

It knows no module: it is handed picks, calls `judge`, and stores what comes back. Only
the picked modules run, and running one again replaces that one result and keeps the rest.

Everything is kept in one file per app, `results.json`:

    journeys.<id>.results.<pick>     one module's result for one journey
    scorecard                        every finding laid against the WCAG 2.2 rules

Walks made for modules live under `walks/<walk>/`, each on a scratch copy of the journey
list, so the real list, its statuses and its runs are never touched.
"""

import fcntl
import json
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from journey.book import read_book, write_json
from journey.errors import ConfigError
from journey.explore import read_probe, read_steps, read_tree
from journey.module import (
    HINT,
    LIGHT,
    UNKNOWN,
    Module,
    Result,
    Shot,
    Step,
    Tools,
    Walked,
    not_checked,
)
from journey.scorecard import Evidence, Scorecard
from journey.scorecard import build as lay_out
from journey.screen import Observation, kind_of, screen_from_dict
from journey.workspace import AppSpace, RunSpace

Say = Callable[[str], None]
Rules = Mapping[str, Mapping[str, tuple[str, ...]]]
WALK_FILE = "walk.json"          # in a scratch walk's run folder: how each journey ended


class Picked(Protocol):
    """One module and the walk it is to judge (journey.modules.Pick is one)."""

    @property
    def module(self) -> Module: ...
    @property
    def walk(self) -> str: ...
    @property
    def key(self) -> str: ...
    @property
    def label(self) -> str: ...
    @property
    def options(self) -> dict[str, str]: ...


# Makes the walk named by the first argument for the journeys named by the second, and
# saves it under the app's `walks/<walk>/`. The third argument is the light walk of each of
# those journeys, where one is saved: a later walk may follow its moves instead of deciding
# them again, and a walk in another language may press only what it pressed. Returns, for
# each journey it did not walk, why.
Walker = Callable[[str, Sequence[str], Mapping[str, Walked]], Mapping[str, str]]


class Watch(Protocol):
    """Whoever wants to know how far a build is (journey.activity, through the pipeline)."""

    def plan(self, walks: Sequence[str], journeys: int) -> None:
        """The walks that will be made, in order, and how many journeys are judged."""
        ...

    def judging(self, done: int, total: int, journey: str) -> None:
        """The walks are over: `done` of `total` journeys are judged; `journey` is next."""
        ...


class Unwatched:
    def plan(self, walks: Sequence[str], journeys: int) -> None:
        pass

    def judging(self, done: int, total: int, journey: str) -> None:
        pass


@dataclass(frozen=True, slots=True)
class Material:
    """One journey's saved walk, and where it came from."""

    walked: Walked
    run: str                     # the run's id
    usable: bool                 # it saved the screens, so modules have something to judge


# ---- the results file ---------------------------------------------------------------------
def read_results(space: AppSpace) -> dict[str, Any]:
    """Everything the modules have said about this app's journeys ({} when nothing yet)."""
    if not space.results.exists():
        return {}
    try:
        data = json.loads(space.results.read_text(encoding="utf-8"))
    except (OSError, ValueError):                # unreadable or not JSON: start afresh
        return {}
    return data if isinstance(data, dict) and isinstance(data.get("journeys", {}), dict) else {}


@contextmanager
def _one_at_a_time(space: AppSpace) -> Iterator[None]:
    """Results are read, added to and written back, with model calls in between: two
    builds at once would each drop what the other found. So only one runs per app."""
    space.root.mkdir(parents=True, exist_ok=True)
    with (space.root / ".results.lock").open("w", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ConfigError("another build is running for this app; wait for it to "
                              "finish") from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _save(space: AppSpace, results: dict[str, Any], rules: Rules) -> None:
    results["at"] = _now()
    results["scorecard"] = scorecard(results, rules).to_dict()
    write_json(space.results, results)


# ---- a walk's saved material, as a module's input ------------------------------------------
def material(space: AppSpace, walk: str, journey: dict[str, Any]) -> Material | None:
    """The newest saved walk of `journey` of the kind `walk`, or None when there is none.
    The light walk is the ordinary run that walked the journey, or a newer light walk made
    for the modules; every other kind lives under `walks/<walk>/`."""
    found = _from_scratch(space.walk(walk), walk, journey)
    if walk != LIGHT:
        return found
    ordinary = _from_run(space, walk, journey)
    if ordinary is None:
        return found
    # a newer light walk made for the modules replaces the ordinary run's only when it is a
    # whole walk: one that was stopped halfway must not stand in for a finished one
    if found is not None and found.run > ordinary.run and found.usable \
            and found.walked.finished:
        return found
    return ordinary


def _from_run(space: AppSpace, walk: str, journey: dict[str, Any]) -> Material | None:
    """From the ordinary run that walked this journey (the list says which)."""
    if journey.get("run_id"):                    # the list says which run walked it:
        named = space.run(journey["run_id"])     # if that run is gone, no other run's steps
        runs = [named] if named.root.is_dir() else []    # may borrow its status
    else:
        runs = _runs(space)                      # a list from before runs were named
    for run in runs:
        steps = [s for s in read_steps(run) if s.get("journey_id") == journey["id"]]
        if steps:
            return _material(run, walk, journey, journey, steps)
    return None


def _from_scratch(scratch: AppSpace, walk: str, journey: dict[str, Any]) -> Material | None:
    """From the newest walk under `walks/<walk>/` that walked this journey. How it ended is
    kept with the run (`walk.json`); the scratch list only knows the latest walk."""
    listed = {j["id"]: j for j in (read_book(scratch) or {}).get("journeys", [])}
    for run in _runs(scratch):
        ended = _read(run.root / WALK_FILE).get("journeys", listed).get(journey["id"])
        steps = [s for s in read_steps(run) if s.get("journey_id") == journey["id"]]
        if ended is not None and steps:
            return _material(run, walk, journey, ended, steps)
    return None


def _runs(space: AppSpace) -> list[RunSpace]:
    """A space's runs, newest first."""
    if not space.runs.is_dir():
        return []
    return [RunSpace(p) for p in sorted((p for p in space.runs.iterdir() if p.is_dir()),
                                        reverse=True)]


def _read(path: Path) -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data


def _material(run: RunSpace, walk: str, journey: dict[str, Any], ended: dict[str, Any],
              steps: list[dict[str, Any]]) -> Material:
    probed = _probed(run)
    out = []
    for s in steps:
        screen = read_tree(run, s.get("tree", ""))
        shot = run.root / s["shot"] if s.get("shot") else None
        out.append(Step(
            name=s.get("screen", ""), screen=screen,
            picture=shot.read_bytes if shot is not None and shot.exists() else None,
            kind=s.get("kind", ""), target=int(s.get("target", -1)),
            action=str(s.get("action", "")), done=bool(s.get("done")),
            text=_typed(s), submit=_submitted(s), direction=_direction(s),
            replayed=bool(s.get("replayed")),
            probed=probed.get(kind_of(screen.elements), {}) if screen is not None else {}))
    theme = (_read(run.meta).get("extra") or {}).get("theme") or {}
    walked = Walked(
        id=journey["id"], name=journey.get("name", journey["id"]),
        goal=journey.get("goal", ""), done_when=journey.get("done_when", ""),
        steps=tuple(out), ended=ended.get("status", ""),
        outcome=ended.get("check") or ended.get("outcome", ""),
        stopped_by=ended.get("stopped_by", ""), walk=walk,
        theme=str(theme.get("wanted", "")), theme_seen=str(theme.get("seen", "")))
    return Material(walked, run.root.name, any(step.screen is not None for step in out))


# Runs made before a step kept what it typed say it only in the step's words:
# `type "Jupiter" in "Search Wikipedia" and search`. Those words cut a long text short, so
# a text that fills them to the limit is not trusted.
TYPED = re.compile(r'type "(.*)" in ')
WORDS_LIMIT = 40


def _typed(step: dict[str, Any]) -> str:
    if "text" in step or step.get("kind") != "type":
        return str(step.get("text", ""))
    found = TYPED.match(str(step.get("action", "")))
    text = found.group(1) if found else ""
    return text if len(text) < WORDS_LIMIT else ""


def _submitted(step: dict[str, Any]) -> bool:
    if "submit" in step:
        return bool(step["submit"])
    return step.get("kind") == "type" and str(step.get("action", "")).endswith(" and search")


def _direction(step: dict[str, Any]) -> str:
    if "direction" in step or step.get("kind") != "scroll":
        return str(step.get("direction", ""))
    return str(step.get("action", "")).rsplit(" ", 1)[-1]


def _probed(run: RunSpace) -> dict[str, dict[str, Any]]:
    """What the walk's probes found, by kind of screen. A probe runs the first time a kind
    of screen is seen, which may be before the journey that later shows it."""
    found: dict[str, dict[str, Any]] = {}
    for s in read_steps(run):
        data = read_probe(run, s.get("probe", ""))
        tree = read_tree(run, s.get("tree", "")) if data else None
        if tree is not None:
            found.setdefault(kind_of(tree.elements), data)
    return found


def save_walk(run: RunSpace, walked: dict[str, Any]) -> None:
    """Keep how each journey of a scratch walk ended, next to the run's screens."""
    write_json(run.root / WALK_FILE, {"journeys": {
        j["id"]: {k: j.get(k, "") for k in ("status", "outcome", "check", "stopped_by")}
        for j in walked.get("journeys", [])}})


# ---- the build -------------------------------------------------------------------------------
def journeys_of(book: dict[str, Any], journey_ids: Sequence[str] = ()) -> list[dict[str, Any]]:
    """The journeys to judge: the named ones, or every journey the walk completed."""
    wanted = set(journey_ids)
    chosen = [j for j in book.get("journeys", [])
              if (j["id"] in wanted if wanted else j.get("status") == "completed")]
    unknown = wanted - {j["id"] for j in chosen}
    if unknown:
        raise ConfigError(f"unknown journeys: {', '.join(sorted(unknown))}")
    if not chosen:
        raise ConfigError("no journey to judge: none is completed yet, and none was named")
    return chosen


def build(space: AppSpace, book: dict[str, Any], picked: Sequence[Picked], rules: Rules,
          tools: Tools, journey_ids: Sequence[str] = (), walker: Walker | None = None,
          rewalk: bool = False, say: Say = lambda line: None,
          watch: Watch | None = None) -> dict[str, Any]:
    """Run the picked modules on the named journeys (default: every completed journey).

    `rules`: every module's rules, for the scorecard. `walker`: makes a walk that is
    missing (None: nothing is walked; modules whose walk is missing say "not checked").
    `rewalk`: make every needed walk again, even when one is saved. `watch` is told the
    plan and how far the judging is. Returns all results."""
    for p in picked:
        if p.module.judge is None:
            raise ConfigError(f"{p.module.key} judges single screenshots only: use "
                              f"`journey use {p.module.key} --png FILE`")
    with _one_at_a_time(space):
        return _build(space, journeys_of(book, journey_ids), picked, rules, tools, walker,
                      rewalk, say, watch or Unwatched())


def _build(space: AppSpace, journeys: list[dict[str, Any]], picked: Sequence[Picked],
           rules: Rules, tools: Tools, walker: Walker | None, rewalk: bool,
           say: Say, watch: Watch) -> dict[str, Any]:
    walks = _walks_needed(picked)
    watch.plan(_walks_to_make(space, walks, journeys, rewalk) if walker is not None else [],
               len(journeys))
    have: dict[tuple[str, str], Material | None] = {}
    why_not: dict[tuple[str, str], str] = {}
    for walk in walks:                           # the light walk first: others build on it
        missing = [j for j in journeys
                   if rewalk or not _usable(material(space, walk, j))]
        before = {j["id"]: found.run for j in missing
                  if (found := material(space, walk, j)) is not None}
        if missing and walker is not None:
            if walk != LIGHT:
                # a walk that sees a journey another way follows its light walk, so that
                # one is made first where there is none yet
                first = [j for j in missing if not _usable(material(space, LIGHT, j))]
                if first:
                    say(f"walking {len(first)} journeys: {LIGHT}")
                    walker(LIGHT, [j["id"] for j in first], {})
            plain = {j["id"]: found.walked for j in missing
                     if _usable(found := material(space, LIGHT, j)) and found is not None}
            say(f"walking {len(missing)} journeys: {walk}")
            for jid, why in walker(walk, [j["id"] for j in missing], plain).items():
                why_not[walk, jid] = why
        for j in journeys:
            have[walk, j["id"]] = material(space, walk, j)
        if missing and walker is not None:       # a walk that was asked for must be the one
            for j in missing:                    # that is judged: never an older one in its place
                found = have[walk, j["id"]]
                if found is not None and found.run == before.get(j["id"]):
                    have[walk, j["id"]] = None
                    why_not.setdefault((walk, j["id"]), "the walk was made again but did not "
                                                        "reach this journey")
    for j in journeys:                           # the light walk, for whoever compares with it
        have.setdefault((LIGHT, j["id"]), material(space, LIGHT, j))
    results = read_results(space)
    results.setdefault("journeys", {})
    for number, j in enumerate(journeys):
        watch.judging(number, len(journeys), j.get("name", j["id"]))
        entry = results["journeys"].setdefault(j["id"], {})
        entry["name"] = j.get("name", j["id"])
        filed = entry.setdefault("results", {})
        try:
            for p in picked:
                found = have.get((p.walk, j["id"]))
                result = _judge(p, found, have.get((LIGHT, j["id"])), tools,
                                why_not.get((p.walk, j["id"]), ""), walker is not None)
                filed[p.key] = {"module": p.module.key, "label": p.label, "walk": p.walk,
                                "run": found.run if found else "", "at": _now(),
                                **result.to_dict()}
                say(f"{entry['name']}: {p.label}: {result.verdict}")
        finally:
            _save(space, results, rules)         # what is done is kept if a call fails
    _save(space, results, rules)
    watch.judging(len(journeys), len(journeys), "")
    return results


def _walks_to_make(space: AppSpace, walks: Sequence[str], journeys: list[dict[str, Any]],
                   rewalk: bool) -> list[str]:
    """The walks a build is about to make, in the order it makes them: each needed walk
    that some journey lacks, and the light walk before the first one that follows it."""
    made: list[str] = []
    for walk in walks:
        missing = [j for j in journeys if rewalk or not _usable(material(space, walk, j))]
        if not missing:
            continue
        if walk != LIGHT and LIGHT not in made and any(
                not _usable(material(space, LIGHT, j)) for j in missing):
            made.append(LIGHT)
        made.append(walk)
    return made


def _walks_needed(picked: Sequence[Picked]) -> list[str]:
    walks = list(dict.fromkeys(p.walk for p in picked))
    if LIGHT in walks or any(p.module.reference for p in picked):
        walks = [LIGHT, *(w for w in walks if w != LIGHT)]
    return walks


def _usable(found: Material | None) -> bool:
    return found is not None and found.usable


def _judge(p: Picked, found: Material | None, plain: Material | None, tools: Tools,
           why_not: str, could_walk: bool) -> Result:
    if found is None:
        return not_checked(why_not or (
            f"the {p.walk} walk of this journey could not be made" if could_walk else
            f"this needs a {p.walk} walk of the journey and none is saved: build again "
            "with a phone connected"))
    walked = replace(found.walked, options=p.options,
                     reference=plain.walked if plain and p.walk != LIGHT else None)
    if p.module.judge is None:
        return not_checked(f"{p.module.key} judges single screenshots only")
    return p.module.judge(tools, walked)


# ---- one screenshot --------------------------------------------------------------------------
def judge_shot(module: Module, tools: Tools, shot: Shot) -> Result:
    """One module on one screenshot from anywhere."""
    if module.judge_shot is None:
        raise ConfigError(f"{module.key} cannot judge a single screenshot; it needs a "
                          "walked journey (`journey build`)")
    return module.judge_shot(tools, shot)


def load_screen(tree: Path) -> Observation:
    """A screen saved by a walk (`shots/0001.json`)."""
    try:
        return screen_from_dict(json.loads(tree.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError) as err:
        raise ConfigError(f"{tree} is not a saved screen: {err}") from err


# ---- the scorecard ---------------------------------------------------------------------------
def scorecard(results: dict[str, Any], rules: Rules) -> Scorecard:
    """Every finding in `results`, laid against the WCAG 2.2 rules."""
    evidence: list[Evidence] = []
    ran: set[str] = set()
    for entry in results.get("journeys", {}).values():
        for key, found in entry.get("results", {}).items():
            if not isinstance(found, dict) or found.get("verdict") == UNKNOWN \
                    or not found.get("module"):
                continue                         # not judged, or not a result at all
            ran.add(found["module"])
            variant = key.partition(":")[2]
            evidence += [Evidence(kind=f["kind"], check=found["module"],
                                  journey=entry.get("name", ""),
                                  where=" · ".join(x for x in (variant, f.get("where")) if x),
                                  detail=f.get("detail", ""))
                         for f in found.get("findings", [])
                         if isinstance(f, dict) and f.get("kind") and f.get("severity") != HINT]
    return lay_out(evidence, rules, ran)
