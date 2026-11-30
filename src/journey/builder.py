"""The builder: run the modules a person picked, on the journeys they picked.

Every module judges the same kind of input (journey.module): one journey as it was
walked. The builder's whole job is to put that input together and hand it over:

1. Work out what the picked modules need. Most judge the light walk. Some judge the
   journey seen another way (with the largest text, in dark mode, in another language,
   or what moved): pictures kept of each screen by one second pass along the light
   walk's route. One needs a walk of its own (by ear). Either is made after the light
   walk of the same journey and is handed it; the second pass follows its moves.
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
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from journey.book import read_book, write_json
from journey.errors import ConfigError
from journey.explore import missing_from, read_probe, read_steps, read_tree
from journey.imaging import theme_of
from journey.module import (
    BLOCKS,
    HINT,
    LIGHT,
    SERIOUS,
    UNKNOWN,
    Module,
    Result,
    Shot,
    Step,
    Tools,
    Walked,
    not_checked,
)
from journey.platform import ANDROID, PlatformProfile
from journey.scorecard import Evidence, Scorecard
from journey.scorecard import build as lay_out
from journey.screen import Observation, kind_of, screen_from_dict, text_grew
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
    folder: Path | None = None   # the run's folder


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
def material(space: AppSpace, walk: str, journey: dict[str, Any],
             lean: bool = False, platform: PlatformProfile = ANDROID) -> Material | None:
    """The newest saved walk of `journey` of the kind `walk`, or None when there is none.

    The light walk is the ordinary run that walked the journey, or a newer light walk made
    for the modules. Every other way of seeing a journey is either a walk of its own under
    `walks/<walk>/` (by ear), or what was captured of each screen that way along the light
    walk's route (dark mode, larger text, another language, what moved).

    A capture, when there is one, always wins over a walk under `walks/<walk>/`: dark mode,
    larger text and the rest are no longer walked, so such a walk is left over from before
    and was not made along the route the modules compare with. It is used only where no
    capture of that way of seeing exists at all.

    `lean`: only to learn which walk would be picked (`.run`): what the walk's probes found
    and the theme its pictures show are left out, which is most of the time it takes.
    `platform`: the one the walk was made on (how a screen's frame is told)."""
    found = _from_scratch(space.walk(walk), walk, journey, lean, platform)
    if walk != LIGHT:
        captured = _from_capture(space, walk, journey, lean, platform)
        return captured if captured is not None else found
    ordinary = _from_run(space, walk, journey, lean, platform)
    if ordinary is None:
        return found
    # a newer light walk made for the modules replaces the ordinary run's only when it is a
    # whole walk: one that was stopped halfway must not stand in for a finished one
    if found is not None and found.run > ordinary.run and found.usable \
            and found.walked.finished:
        return found
    return ordinary


CAPTURED = "captured"        # in a run's record: the ways of seeing its walk captured
# Ways of seeing that are kept by a probe and not as pictures: they are read on the walk's
# own screens. Every other way has pictures of its own, and without them nothing to judge.
NO_PICTURES = ("motion",)


def _from_capture(space: AppSpace, walk: str, journey: dict[str, Any],
                  lean: bool = False, platform: PlatformProfile = ANDROID) -> Material | None:
    """The journey seen another way, from pictures kept of each of its screens: the same
    steps, each with the screen as that way showed it. They are kept by the second pass
    along the saved route (`walks/capture/`), or by a light walk that was asked to capture
    as it went: whichever is newer. None when neither captured this way."""
    passes = []
    for run in _runs(space.captures):            # newest first
        steps = [s for s in _steps(run, lean) if s.get("journey_id") == journey["id"]]
        ended = _read(run.root / WALK_FILE).get("journeys", {}).get(journey["id"])
        if steps and ended is not None and _captured(run, walk):
            passes.append(lambda run=run, ended=ended, steps=steps: _material(
                run, walk, journey, ended, steps, variant=walk, lean=lean, platform=platform))
    found = _newest_whole(passes)
    light = material(space, LIGHT, journey, lean, platform)
    if light is not None and light.folder is not None and (found is None or light.run > found.run):
        run = RunSpace(light.folder)
        steps = [s for s in _steps(run, lean) if s.get("journey_id") == journey["id"]]
        if steps and _captured(run, walk):
            ended = {"status": light.walked.ended, "outcome": light.walked.outcome,
                     "stopped_by": light.walked.stopped_by}
            found = _material(run, walk, journey, ended, steps, variant=walk, lean=lean,
                              platform=platform)
    return found


def _captured(run: RunSpace, walk: str) -> bool:
    return walk in ((_read(run.meta).get("extra") or {}).get(CAPTURED) or ())


def _shown(run: RunSpace, variant: str, lean: bool = False, platform: PlatformProfile = ANDROID
           ) -> dict[str, dict[str, str]]:
    """The files of each screen (by its frame) as `variant` showed it. A screen is
    captured the first time a journey reaches it, which may be in another journey's steps."""
    found: dict[str, dict[str, str]] = {}
    for s in _steps(run, lean):
        files = (s.get("variants") or {}).get(variant)
        if not files or files.get("same") is False:
            continue                             # it showed another screen: not this one's
        frame = files.get("frame") or ""
        if not frame:                            # saved before pictures named their frame
            tree = _tree(run, s.get("tree", ""), lean)
            frame = platform.frame_of(tree.elements) if tree is not None else ""
        if frame:
            found.setdefault(frame, files)
    return found


def _from_run(space: AppSpace, walk: str, journey: dict[str, Any],
              lean: bool = False, platform: PlatformProfile = ANDROID) -> Material | None:
    """From the ordinary run that walked this journey (the list says which)."""
    if journey.get("run_id"):                    # the list says which run walked it:
        named = space.run(journey["run_id"])     # if that run is gone, no other run's steps
        runs = [named] if named.root.is_dir() else []    # may borrow its status
    else:
        runs = _runs(space)                      # a list from before runs were named
    for run in runs:
        steps = [s for s in _steps(run, lean) if s.get("journey_id") == journey["id"]]
        if steps:
            return _material(run, walk, journey, journey, steps, lean=lean, platform=platform)
    return None


def _from_scratch(scratch: AppSpace, walk: str, journey: dict[str, Any],
                  lean: bool = False, platform: PlatformProfile = ANDROID) -> Material | None:
    """From the newest walk under `walks/<walk>/` that walked this journey. How it ended is
    kept with the run (`walk.json`); the scratch list only knows the latest walk."""
    listed = {j["id"]: j for j in (read_book(scratch) or {}).get("journeys", [])}
    walks = []
    for run in _runs(scratch):
        ended = _read(run.root / WALK_FILE).get("journeys", listed).get(journey["id"])
        steps = [s for s in _steps(run, lean) if s.get("journey_id") == journey["id"]]
        if ended is not None and steps:
            walks.append(lambda run=run, ended=ended, steps=steps: _material(
                run, walk, journey, ended, steps, lean=lean, platform=platform))
    return _newest_whole(walks)


def _newest_whole(newest_first: Sequence[Callable[[], Material]]) -> Material | None:
    """The newest of these walks that is whole: it got to an end and kept its screens. A
    walk a person stopped halfway must not hide the finished one made before it. When
    none is whole, the newest of all (it says why there is nothing to judge)."""
    first: Material | None = None
    for read in newest_first:
        found = read()
        if found.usable and found.walked.finished:
            return found
        first = first or found
    return first


def _steps(run: RunSpace, lean: bool) -> Sequence[dict[str, Any]]:
    """A run's steps. `lean`: kept from the last time the file was read, while it has not
    changed; they are only looked at then, never changed nor handed to a module."""
    return _kept(run, run.steps.name, "steps") if lean else read_steps(run)


def _tree(run: RunSpace, file: str, lean: bool) -> Observation | None:
    """A saved screen, kept as `_steps` keeps steps when `lean`."""
    return _kept(run, file, "tree") if lean and file else read_tree(run, file)


def _kept(run: RunSpace, file: str, kind: str) -> Any:
    try:
        seen = (run.root / file).stat()
    except OSError:
        return () if kind == "steps" else None
    return _read_once(str(run.root), file, kind, seen.st_mtime_ns, seen.st_size)


@lru_cache(maxsize=8192)
def _read_once(root: str, file: str, kind: str, mtime_ns: int, size: int) -> Any:
    run = RunSpace(Path(root))
    return tuple(read_steps(run)) if kind == "steps" else read_tree(run, file)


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
              steps: list[dict[str, Any]], variant: str = "", lean: bool = False,
              platform: PlatformProfile = ANDROID) -> Material:
    """`variant`: read each step's screen as the walk captured it that way ("dark"), not
    as the walk itself saw it. A way that keeps no pictures of its own (what moved, found
    by a probe) reads the walk's own screens. When no screen of the journey was captured
    that way (the phone could not show it), the material has no screens and is not usable."""
    probed = {} if lean else _probed(run)
    own = bool(variant) and variant not in NO_PICTURES   # it has pictures of its own
    shown = _shown(run, variant, lean, platform) if own else {}
    out = []
    for s in steps:
        screen = _tree(run, s.get("tree", ""), lean)
        shot = run.root / s["shot"] if s.get("shot") else None
        if own:                                  # this kind of screen, as the variant shows
            # it. A screen with no picture kept this way has nothing to judge here: the
            # light screen is never put in its place.
            files = shown.get(platform.frame_of(screen.elements)) if screen is not None else None
            probes = probed.get(kind_of(screen.elements), {}) \
                if screen is not None and probed else {}
            light = screen
            screen = _tree(run, files["tree"], lean) if files else None
            shot = run.root / files["shot"] if files else None
            out.append(Step(
                name=s.get("screen", ""), screen=screen,
                picture=shot.read_bytes if shot is not None and shot.exists() else None,
                kind=s.get("kind", ""), action=str(s.get("action", "")),
                done=bool(s.get("done")), replayed=bool(s.get("replayed")), probed=probes,
                missing="" if lean else _missing(light, screen, s, variant, platform),
                grew=text_grew(light, screen)
                if variant == LARGE_TEXT and light is not None and screen is not None
                and not lean else None))
            continue
        out.append(Step(
            name=s.get("screen", ""), screen=screen,
            picture=shot.read_bytes if shot is not None and shot.exists() else None,
            kind=s.get("kind", ""), target=int(s.get("target", -1)),
            action=str(s.get("action", "")), done=bool(s.get("done")),
            text=_typed(s), submit=_submitted(s), direction=_direction(s),
            replayed=bool(s.get("replayed")),
            probed=probed.get(kind_of(screen.elements), {})
            if screen is not None and probed else {}))
    theme = (_read(run.meta).get("extra") or {}).get("theme") or {}
    wanted, seen = str(theme.get("wanted", "")), str(theme.get("seen", ""))
    if own:
        # a captured way of seeing has its own theme. For dark mode it is measured from
        # the pictures: an app that keeps a theme of its own stays light when the phone
        # goes dark, and light pictures must not be judged as dark ones
        wanted, seen = (DARK, "" if lean else _theme_shown(out)) if variant == DARK \
            else ("", "")
    walked = Walked(
        id=journey["id"], name=journey.get("name", journey["id"]),
        goal=journey.get("goal", ""), done_when=journey.get("done_when", ""),
        steps=tuple(out), ended=ended.get("status", ""),
        outcome=ended.get("check") or ended.get("outcome", ""),
        stopped_by=ended.get("stopped_by", ""), walk=walk,
        theme=wanted, theme_seen=seen, captured=bool(variant))
    return Material(walked, run.root.name, any(step.screen is not None for step in out),
                    run.root)


DARK, LARGE_TEXT = "dark", "large-text"      # captured ways of seeing that code can check


def _theme_shown(steps: list[Step]) -> str:
    """The theme most of these pictures plainly show ("light" or "dark"; "" when none
    plainly shows either)."""
    themes = Counter(theme_of(step.picture()) for step in steps if step.picture is not None)
    themes.pop("", None)
    return themes.most_common(1)[0][0] if themes else ""


def _missing(light: Observation | None, shown: Observation | None, step: dict[str, Any],
             variant: str, platform: PlatformProfile) -> str:
    """The name of the control this move used, when the same screen seen another way
    (`shown`) does not have it. "" when it is there, and "" when that cannot be told.
    Only a picture taken at this very move is of the screen the move was made on: a later
    move on the same screen may use something that was scrolled to since."""
    own = (step.get("variants") or {}).get(variant)
    if not own or own.get("same") is False or light is None or shown is None:
        return ""
    return missing_from(light, int(step.get("target", -1)), shown, platform)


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
    missing, or a second pass whose pictures are older than the journey's light walk (None:
    nothing is walked; modules whose walk is missing say "not checked").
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
    platform = tools.platform

    def found_for(walk: str, journey: dict[str, Any]) -> Material | None:
        return material(space, walk, journey, platform=platform)

    watch.plan(_walks_to_make(space, walks, journeys, rewalk, platform)
               if walker is not None else [], len(journeys))
    have: dict[tuple[str, str], Material | None] = {}
    why_not: dict[tuple[str, str], str] = {}
    # the run each journey has of each walk before anything is walked: one walk can make
    # several of them at once (the light walk captures dark mode, larger text...)
    earlier = {(walk, j["id"]): found.run for walk in walks for j in journeys
               if (found := found_for(walk, j)) is not None}
    asked: dict[str, tuple[list[dict[str, Any]], dict[str, str]]] = {}
    for walk in walks:                           # the light walk first: others build on it
        missing = [j for j in journeys if rewalk or not _current(space, walk, j, platform)]
        before = {j["id"]: earlier[walk, j["id"]] for j in missing
                  if (walk, j["id"]) in earlier}
        if rewalk:                               # a walk made earlier in this build counts
            missing = [j for j in missing
                       if (found := found_for(walk, j)) is None
                       or not _usable(found) or found.run == before.get(j["id"])]
        if missing and walker is not None:
            if walk != LIGHT:
                # a walk that sees a journey another way follows its light walk, so that
                # one is made first where there is none yet
                first = [j for j in missing if not _usable(found_for(LIGHT, j))]
                if first:
                    say(f"walking {len(first)} journeys: {LIGHT}")
                    walker(LIGHT, [j["id"] for j in first], {})
            plain = {j["id"]: found.walked for j in missing
                     if _usable(found := found_for(LIGHT, j)) and found is not None}
            say(f"walking {len(missing)} journeys: {walk}")
            for jid, why in walker(walk, [j["id"] for j in missing], plain).items():
                why_not[walk, jid] = why
        asked[walk] = (missing if walker is not None else [], before)
    # Only now, with every walk made, is each journey's material looked up: one second pass
    # keeps every way of seeing at once, and the pass made for a later kind (French) may
    # also be the newest picture of an earlier one (dark mode).
    for walk in walks:
        for j in journeys:
            have[walk, j["id"]] = found_for(walk, j)
        missing, before = asked[walk]
        for j in missing:                        # a walk that was asked for must be the one
            found = have[walk, j["id"]]          # that is judged: never an older one in its place
            if found is not None and found.run == before.get(j["id"]):
                have[walk, j["id"]] = None
                why_not.setdefault((walk, j["id"]), "the walk was made again but did not "
                                                    "reach this journey")
    for j in journeys:                           # the light walk, for whoever compares with it
        have.setdefault((LIGHT, j["id"]), found_for(LIGHT, j))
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
                   rewalk: bool, platform: PlatformProfile = ANDROID) -> list[str]:
    """The walks a build is about to make, in the order it makes them: each needed walk
    that some journey lacks, and the light walk before the first one that follows it."""
    made: list[str] = []
    for walk in walks:
        missing = [j for j in journeys if rewalk or not _current(space, walk, j, platform)]
        if not missing:
            continue
        if walk != LIGHT and LIGHT not in made and any(
                not _usable(material(space, LIGHT, j, platform=platform)) for j in missing):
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


def _current(space: AppSpace, walk: str, journey: dict[str, Any],
             platform: PlatformProfile = ANDROID) -> bool:
    """A usable walk of this kind is saved for the journey, and when it is pictures a
    second pass kept, they are not older than the journey's light walk: pictures taken
    along an older route are taken again (as `mark_judged_on` calls them out of date)."""
    found = material(space, walk, journey, platform=platform)
    if not _usable(found) or found is None:
        return False
    if walk == LIGHT or not found.walked.captured:
        return True
    light = material(space, LIGHT, journey, lean=True, platform=platform)
    return not _older_than_light(found.run, light.run if light is not None else "")


def _older_than_light(run: str, light: str) -> bool:
    """The run `run` was made before the journey's light walk `light` (run ids sort by
    time; "" when there is none)."""
    return bool(run) and bool(light) and run < light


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
                                  detail=f.get("detail", ""),
                                  # as a module's own verdict goes: serious or worse fails
                                  breaks=f.get("severity", SERIOUS) in (BLOCKS, SERIOUS))
                         for f in found.get("findings", [])
                         if isinstance(f, dict) and f.get("kind") and f.get("severity") != HINT]
    return lay_out(evidence, rules, ran)


# ---- how current each result is --------------------------------------------------------------
def mark_judged_on(space: AppSpace, results: dict[str, Any],
                   book: dict[str, Any] | None = None, platform: PlatformProfile = ANDROID) -> int:
    """Say on each result which walk it was judged on, and whether that walk is still the
    one to judge; return how many are not. `judged_on` is the kind of walk its run is ("the
    light walk", "the second pass", "the by-ear walk"; "" when it names no saved run).

    A result is out of date when its walk is older than the journey's light walk (the route
    every other way of seeing is compared with), or when a newer saved walk of its own kind
    would now be picked (`material`). Each result gets
    `out_of_date` (True or False) and `out_of_date_why` (a few words, "" when current). Not
    written to the file: a walk made later makes a result out of date without touching it.

    `book`: the app's journey list (read from `space` when not given). A journey that is no
    longer on it, and a result that names no walk, cannot be told and count as current."""
    listed = {j["id"]: j for j in (book if book is not None else read_book(space) or {})
              .get("journeys", [])}
    picked: dict[tuple[str, str], str] = {}

    def now(walk: str, journey: dict[str, Any]) -> str:
        if (walk, journey["id"]) not in picked:
            found = material(space, walk, journey, lean=True, platform=platform)
            picked[walk, journey["id"]] = found.run if found is not None else ""
        return picked[walk, journey["id"]]

    stale = 0
    for jid, entry in results.get("journeys", {}).items():
        journey = listed.get(jid)
        for found in (entry.get("results") or {}).values():
            if not isinstance(found, dict):
                continue
            walk, run, why = str(found.get("walk") or ""), str(found.get("run") or ""), ""
            found["judged_on"] = _kind_of_run(space, walk, run)
            if journey is not None and walk:
                light, own = now(LIGHT, journey), now(walk, journey)
                if _older_than_light(run, light):
                    why = "the journey was walked again since"
                elif own and own != run:
                    why = "a newer walk of this kind is saved"
            found["out_of_date"], found["out_of_date_why"] = bool(why), why
            stale += bool(why)
    return stale


def _kind_of_run(space: AppSpace, walk: str, run: str) -> str:
    """What kind of walk the run `run` is, by where it is saved."""
    if not _a_run(run):
        return ""
    if (space.captures.runs / run).is_dir():
        return "the second pass"
    if (space.runs / run).is_dir() or (space.walk(LIGHT).runs / run).is_dir():
        return "the light walk"
    return f"the {walk} walk" if walk and (space.walk(walk).runs / run).is_dir() else ""


def _a_run(run: str) -> bool:
    """A run folder's name and nothing else (a hand-edited file must not reach elsewhere)."""
    return bool(run) and Path(run).name == run and run not in (".", "..")


def out_of_date_line(stale: int, app_id: str) -> str:
    """The warning `journey build` and `journey scorecard` end with ("" when none)."""
    if not stale:
        return ""
    were = "result was" if stale == 1 else "results were"
    return f"{stale} {were} judged on an older walk: run `journey build {app_id}` again"
