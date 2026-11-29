"""The three stages, wired. This is the composition root: the one place that builds real
adapters (the Claude Code model, the adb device) and hands them to the stage logic, which
only knows the interfaces.

    research(app)  ->  book.json            journeys from public information
    analyze(app)   ->  source.json          screens and paths in the code
    explore(app)   ->  runs/<id>/           the walk: screenshots, steps, coverage, report
    build(app)     ->  results.json         the picked modules, on the walked journeys
    lessons(app)   ->  lessons.json         what the run suggests changing in journey itself
"""

import json
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from journey import builder, modules
from journey.activity import Activity, running
from journey.book import BookStore, read_book, read_events, write_json
from journey.catalog import App, Platform
from journey.config import Settings
from journey.coverage import Coverage, measure, seen_from_steps
from journey.device import AndroidDevice
from journey.device.conditions import (
    DARK,
    LARGE_TEXT,
    LIGHT_MODE,
    Condition,
    applied,
    language,
)
from journey.errors import ConfigError, DeviceError, JourneyError
from journey.explore import (
    Explorer,
    ExploreResult,
    Recorded,
    Recorder,
    Replayer,
    RunRecord,
    Script,
    Verifier,
    read_steps,
)
from journey.explore import prompts as explore_prompts
from journey.lessons import LessonBook, Reflection, collect, reflect
from journey.live import app_state
from journey.llm import LLM, AnthropicAPILLM, ClaudeCodeLLM
from journey.module import LIGHT, Tools, Walked
from journey.report import write_report
from journey.research import Researcher, ResearchResult
from journey.research.sources import SourceChecker
from journey.safety import Guard
from journey.safety.known import KnownPresses, known_controls
from journey.source import SourceMap, analyze, commit_of, ensure_checkout
from journey.stopping import QuietWindow
from journey.workspace import AppSpace, Workspace

log = logging.getLogger(__name__)


def make_llm(s: Settings, effort: str = "") -> LLM:
    """The model behind the configured backend, at `effort` (or the default one)."""
    if s.backend == "api":
        return AnthropicAPILLM(s.model, effort or s.effort, image_max_side=s.model_image_side)
    return ClaudeCodeLLM(s.model, effort or s.effort, image_max_side=s.model_image_side)


@dataclass(frozen=True, slots=True)
class Context:
    settings: Settings
    workspace: Workspace
    app: App
    platform: Platform

    @property
    def space(self) -> AppSpace:
        return self.workspace.app(self.app, self.platform)

    def llm(self, effort: str = "") -> LLM:
        return make_llm(self.settings, effort)

    def snapshot(self, named: str = "") -> str:
        """The emulator snapshot a walk starts from: the one named on the command line,
        else this app's own, else the one in the settings ("" when none is set)."""
        return named or self.app.snapshot or self.settings.snapshot

    def stop_requested(self) -> bool:
        return (self.space.root / "stop").exists()

    def clear_stop(self) -> None:
        (self.space.root / "stop").unlink(missing_ok=True)


def research(ctx: Context, llm: LLM | None = None,
             checker: SourceChecker | None = None) -> ResearchResult:
    """Stage 1. `checker` opens every cited page and looks for the quote; the default one
    reads the public web."""
    checker = checker or SourceChecker(cache_dir=ctx.space.research / "pages")
    with BookStore(ctx.space) as store:
        book = store.open(ctx.app.id, ctx.platform.value)
        ctx.clear_stop()
        researcher = Researcher(llm or ctx.llm(), book, ctx.space,
                                QuietWindow(ctx.settings.quiet_seconds),
                                parallel=ctx.settings.research_parallel,
                                should_stop=ctx.stop_requested, checker=checker)
        with running(ctx.space, "research", "Research", [RESEARCH]) as activity:
            activity.step(RESEARCH[0])
            done = researcher.run(ctx.app, ctx.platform)
            activity.note(done.stopped)
            return done


def analyze_source(ctx: Context, source_dir: Path | None = None, version: str = "") -> SourceMap:
    """Count screens and paths for `ctx.platform`. `source_dir`: an existing checkout to
    read; otherwise the repository is cloned into the workspace (at the tag matching
    `version`, when given)."""
    repo = ctx.app.repo(ctx.platform)
    if source_dir is None and not repo:
        raise ConfigError(f"no source for {ctx.app.id} on {ctx.platform.label}: set "
                          f"{ctx.platform.value}_repo in apps.toml, or pass --source FOLDER")
    root = ensure_checkout(repo, ctx.workspace.checkout(repo), version, source_dir)
    source = analyze(ctx.app, ctx.platform, root, commit_of(root))
    write_json(ctx.space.source, source.to_dict())
    return source


def explore(ctx: Context, serial: str = "", snapshot: str = "", rewalk: bool = False,
            llm: LLM | None = None, device: AndroidDevice | None = None) -> ExploreResult:
    if ctx.platform is not Platform.ANDROID:
        raise ConfigError("the explorer drives Android today; iOS is counted from source only")
    with running(ctx.space, "explore", "Walk of the app", [EXPLORE, WRAP]) as activity:
        with BookStore(ctx.space) as store:
            book = store.open(ctx.app.id, ctx.platform.value)
            if not book.journeys:
                raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")
            ctx.clear_stop()                 # ours to clear: we hold the app's lock
            activity.step(EXPLORE[0])
            package = ctx.app.package(ctx.platform)
            phone = _phone(serial, device)
            try:
                snapshot = ctx.snapshot(snapshot)
                if snapshot:
                    log.info("loading emulator snapshot %s", snapshot)
                    phone.load_snapshot(snapshot)
                if not phone.installed(package):
                    raise ConfigError(f"{package} is not installed on {phone.serial}")
                if rewalk:                   # only now: nothing is thrown away for a phone
                    book.reset_walks("journey", everything=True)     # that cannot walk
                run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                record = RunRecord(run_id=run_id, app=ctx.app.id, platform=ctx.platform.value,
                                   model=ctx.settings.model, effort=ctx.settings.explore_effort,
                                   prompt_version=explore_prompts.VERSION, device=phone.serial,
                                   app_version=phone.app_version(package), snapshot=snapshot,
                                   extra={"screen_reader": phone.reader.name,
                                          "model_image_side": ctx.settings.model_image_side})
                explorer = Explorer(
                    llm=llm or ctx.llm(ctx.settings.explore_effort), device=phone,
                    # the second look at "completed" is one judgement call per journey: full effort
                    verifier=Verifier(llm or ctx.llm()),
                    guard=Guard(package, restorable=bool(snapshot)), book=book,
                    recorder=Recorder(ctx.space.run(run_id)),
                    quiet=QuietWindow(ctx.settings.quiet_seconds),
                    app=ctx.app, platform=ctx.platform, record=record,
                    max_moves_per_journey=ctx.settings.max_moves_per_journey,
                    max_free_moves=ctx.settings.max_free_moves, should_stop=ctx.stop_requested,
                    settle_seconds=ctx.settings.settle_seconds, theme=LIGHT)
                with applied(phone, LIGHT_MODE):     # the walk of the list is a light walk
                    result = explorer.run()
                activity.note(result.stopped)
            finally:
                phone.close()                # stops the screen helper, gives the emulator back
        activity.step(WRAP[0])           # the app's lock is free; the record goes on
        finish_run(ctx, run_id)
        try:                             # best effort: a run is complete without its lessons
            lessons(ctx, run_id)
        except JourneyError as err:
            log.warning("no lessons from this run: %s", err)
    return result


def check_phone(ctx: Context, serial: str = "", snapshot: str = "",
                device: AndroidDevice | None = None) -> None:
    """Raise ConfigError now if a walk could not start: no emulator, or the app (or the
    snapshot the walk starts from) is not on it. Asked before anything that costs."""
    if ctx.platform is not Platform.ANDROID:
        raise ConfigError("the explorer drives Android today; iOS is counted from source only")
    phone = device or AndroidDevice(serial=serial)
    try:
        named = ctx.snapshot(snapshot)
        if named:                        # the app is whatever the snapshot holds
            if named not in phone.snapshots():
                raise ConfigError(f"{phone.serial} has no snapshot named {named!r}; save "
                                  f"it with `journey snapshot save {named}`")
        elif not phone.installed(ctx.app.package(ctx.platform)):
            raise ConfigError(f"{ctx.app.package(ctx.platform)} is not installed on "
                              f"{phone.serial}")
    finally:
        phone.close()


# The steps a command's record names (journey.activity): (key, what a person reads).
RESEARCH = ("research", "Research")
SOURCE = ("source", "Count the source")
EXPLORE = ("explore", "Walk the app")
WRAP = ("wrap", "Report and lessons")
JUDGE = ("judge", "Modules")


def walk_step(kind: str) -> tuple[str, str]:
    """The step of a walk made for modules: ("walk:large-text", "Large text walk")."""
    name = kind.replace(LANGUAGE, "language ").replace("-", " ")
    return f"walk:{kind}", f"{name[:1].upper()}{name[1:]} walk"


class _BuildWatch:
    """Writes a build's plan and its judging into the command's record."""

    def __init__(self, activity: Activity) -> None:
        self._activity = activity

    def plan(self, walks: Sequence[str], journeys: int) -> None:
        self._activity.plan([*(walk_step(w) for w in walks), JUDGE])

    def judging(self, done: int, total: int, journey: str) -> None:
        self._activity.step(JUDGE[0])
        self._activity.progress(done, total, journey)


def _phone(serial: str, device: AndroidDevice | None) -> AndroidDevice:
    """The phone a walk drives. One we open ourselves is claimed for the walk, so no other
    journey process (for any app, in any workspace) drives the same emulator; a phone
    handed in is its owner's business."""
    if device is not None:
        return device
    phone = AndroidDevice(serial=serial)
    try:
        phone.claim()
    except JourneyError:
        phone.close()
        raise
    return phone


# The phone settings a walk can be made under, by the walk's name. A walk named
# "language=fr" sets the app's language. A walk no setting is named for ("by-ear",
# "motion") is one a module brings its own equipment to: a way of perceiving, or a probe.
# Every walk also names its theme: dark for the dark walk, light for every other one. The
# phone is set to it for the walk, and the app is seen to show it (journey.explore.agent).
SETTINGS: dict[str, Condition] = {"large-text": LARGE_TEXT, "dark": DARK}
DARK_WALK = "dark"
# What each walk is, in a sentence, for whoever reads its name (the dashboard, the docs).
WALKS_ABOUT: dict[str, str] = {
    LIGHT: "The ordinary walk, with the phone and the app in light mode. Every other walk "
           "follows the route it found.",
    DARK_WALK: "The same route with the phone and the app in dark mode.",
    "large-text": "The same route with the phone's text at its largest (200%).",
    "motion": "The same route; each new screen is first watched for a few seconds without "
              "a touch, to see what moves or vanishes by itself.",
    "by-ear": "Walked with no picture: the agent gets only what a screen reader says and "
              "finds its own way.",
    "language": "The same route with the app set to another language.",
}
LANGUAGE = "language="
NO_IDS = ("this app's screens have no ids to tell controls apart by, so a walk in another language "
          "cannot be kept safe (the guard cannot read the words); judge single screenshots "
          "instead: `journey use localization --png FILE --language CODE`")
STOPPED = "stopped by a person (`journey stop`) before this walk began"


def build(ctx: Context, picked: Sequence[modules.Pick], journey_ids: Sequence[str] = (),
          serial: str = "", rewalk: bool = False, walk: bool = True, llm: LLM | None = None,
          device: AndroidDevice | None = None, snapshot: str = "",
          say: Callable[[str], None] = lambda line: None) -> dict[str, Any]:
    """Run the picked modules on the named journeys (default: every completed journey).

    A module judges what a walk saved. Walks that are missing are made first, on the
    phone (`walk=False`: never; modules whose walk is missing say "not checked"). `rewalk`
    makes every needed walk again. Every walk starts from the emulator snapshot that is
    set (`snapshot`, the app's own, or the setting), and a walk under a setting follows
    the light walk's moves where it can. Only `results.json` and the scratch walks are
    written; the journey list and its runs are not touched."""
    book = read_book(ctx.space)
    if book is None:
        raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")

    walks_made = 0
    tools = Tools(llm or ctx.llm(ctx.settings.access_effort))
    with running(ctx.space, "build", "Modules run") as activity:

        def walker(kind: str, ids: Sequence[str], plain: Mapping[str, Walked]
                   ) -> Mapping[str, str]:
            # a stop asked for during one walk of this build also stops the walks after it
            nonlocal walks_made
            walks_made += 1
            activity.step(*walk_step(kind), total=len(ids))
            left = walk_for_modules(ctx, kind, ids, plain, serial, llm, device, snapshot,
                                    first=walks_made == 1)
            if left:
                activity.note(next(iter(left.values())))
            return left

        return builder.build(ctx.space, book, picked, modules.rules(), tools, journey_ids,
                             walker if walk else None, rewalk, say, _BuildWatch(activity))


def walk_for_modules(ctx: Context, kind: str, journey_ids: Sequence[str],
                     plain: Mapping[str, Walked] | None = None, serial: str = "",
                     llm: LLM | None = None, device: AndroidDevice | None = None,
                     snapshot: str = "", first: bool = True) -> dict[str, str]:
    """Walk journeys again, the way `kind` names, and save the walk for modules to judge.

    `kind`: "light"; a phone setting ("large-text", "dark": the phone is set that way for
    the walk and put back afterwards); "language=fr" (the app is set to that language and
    put back); or a walk a module brings equipment to ("by-ear": the agent gets only what
    a screen reader says; "motion": each new screen is watched).

    `plain`: the light walk of each journey, where one is saved. A walk that sees the
    journey another way follows its moves instead of asking the model for each one
    (journey.explore.replay); the model decides only where the screen no longer matches.
    Not so for the light walk itself, nor for a walk the agent must find its own way
    through (by ear). In another language, only what the light walk pressed may be pressed.

    The walk starts from the emulator snapshot that is set, and runs on a scratch copy of
    the journey list in its own folder, so the real list, its statuses and its runs are
    not touched. Returns, for each journey that was not walked, why.

    `first`: this is the first walk of the command. An old stop request is cleared for it;
    for a later walk, a stop request means the person asked during the walk before, and
    nothing more is walked."""
    if ctx.platform is not Platform.ANDROID:
        raise ConfigError("walks drive Android today; iOS is counted from source only")
    owners = [m for m in modules.ALL if m.walk == kind and (m.view or m.probe)]
    if kind != LIGHT and kind not in SETTINGS and not kind.startswith(LANGUAGE) and not owners:
        raise ConfigError(f"unknown walk {kind!r}; known: light, {', '.join(SETTINGS)}, "
                          f"{LANGUAGE}CODE, "
                          + ", ".join(m.walk for m in modules.ALL if m.view or m.probe))
    main = read_book(ctx.space)
    if main is None:
        raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")
    chosen = builder.journeys_of(main, journey_ids)
    plain = plain or {}
    known = Pressed.by(plain.values())
    if kind.startswith(LANGUAGE) and not known.tapped:
        return {j["id"]: NO_IDS for j in chosen}
    if not first and ctx.stop_requested():
        return {j["id"]: STOPPED for j in chosen}
    with BookStore(ctx.space) as real:           # one walk at a time on this app:
        real.open(ctx.app.id, ctx.platform.value)    # an ordinary run holds the same lock
        if first:
            ctx.clear_stop()                     # only the lock's holder may clear it
        phone = _phone(serial, device)
        try:
            _walk(ctx, kind, chosen, main, plain, known, phone, llm, ctx.snapshot(snapshot))
        finally:
            phone.close()
    return {}


@dataclass(frozen=True, slots=True)
class Pressed:
    """What the light walks pressed, said without words (journey.safety.known), kept
    apart by how: a walk in another language may do to a control only what was done."""

    tapped: frozenset[str] = frozenset()
    typed: frozenset[str] = frozenset()
    held: frozenset[str] = frozenset()

    @classmethod
    def by(cls, walks: Iterable[Walked]) -> "Pressed":
        used: dict[str, list[tuple[Any, int]]] = {"tap": [], "type": [], "long_press": []}
        for walked in walks:
            for step in walked.steps:
                if step.done and step.screen is not None and step.kind in used:
                    used[step.kind].append((step.screen, step.target))
        return cls(known_controls(used["tap"]), known_controls(used["type"]),
                   known_controls(used["long_press"]))


def recipes(plain: Mapping[str, Walked]) -> dict[str, Script]:
    """Each journey's light walk as a recipe a later walk can follow. Only a walk that got
    to the journey's end is one: a walk that was blocked has no route to follow."""
    scripts = {}
    for journey_id, walked in plain.items():
        last = walked.steps[-1] if walked.steps else None
        if walked.ended != "completed" or last is None or last.screen is None:
            continue
        moves = tuple(Recorded(screen=s.screen, name=s.name, kind=s.kind, target=s.target,
                               text=s.text, submit=s.submit, direction=s.direction)
                      for s in walked.steps if s.done and s.kind and s.screen is not None)
        scripts[journey_id] = Script(moves=moves, end=last.screen, end_name=last.name,
                                     outcome=walked.outcome)
    return scripts


def _walk(ctx: Context, kind: str, chosen: list[dict[str, Any]], main: dict[str, Any],
          plain: Mapping[str, Walked], known: Pressed, phone: AndroidDevice,
          llm: LLM | None, snapshot: str) -> None:
    scratch = ctx.space.walk(kind)
    scratch.root.mkdir(parents=True, exist_ok=True)
    reset = {"status": "proposed", "shots": [], "run_id": "", "outcome": "", "check": "",
             "stopped_by": ""}
    write_json(scratch.book, {**main, "journeys": [{**j, **reset} for j in chosen],
                              "phase": "", "phase_detail": ""})
    scratch.events.unlink(missing_ok=True)
    package = ctx.app.package(ctx.platform)
    if snapshot:
        log.info("loading emulator snapshot %s", snapshot)
        phone.load_snapshot(snapshot)
    if not phone.installed(package):
        raise ConfigError(f"{package} is not installed on {phone.serial}")
    theme = DARK_WALK if kind == DARK_WALK else LIGHT
    try:
        setting = (language(kind.removeprefix(LANGUAGE), package)
                   if kind.startswith(LANGUAGE) else SETTINGS.get(kind))
    except DeviceError as err:
        raise ConfigError(str(err)) from err
    conditions = [DARK if theme == DARK_WALK else LIGHT_MODE,
                  *([setting] if setting is not None and setting is not DARK else [])]
    owners = [m for m in modules.ALL if m.walk == kind]
    view = next((m.view for m in owners if m.view is not None), None)
    # the light walk is the route itself, and a walk with its own way of perceiving (by
    # ear) is about finding the way: neither follows a recipe
    replayer = Replayer(recipes(plain)) if kind != LIGHT and view is None else None
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    with BookStore(scratch) as store:
        book = store.open(ctx.app.id, ctx.platform.value)
        record = RunRecord(run_id=run_id, app=ctx.app.id, platform=ctx.platform.value,
                           model=ctx.settings.model, effort=ctx.settings.explore_effort,
                           prompt_version=explore_prompts.VERSION, device=phone.serial,
                           app_version=phone.app_version(package), snapshot=snapshot,
                           extra={"walk": kind})
        explorer = Explorer(
            llm=llm or ctx.llm(ctx.settings.explore_effort), device=phone,
            verifier=Verifier(llm or ctx.llm()),
            # in another language the guard cannot read the words: only known controls
            guard=(KnownPresses(package, known.tapped, known.typed, known.held,
                                restorable=bool(snapshot))
                   if kind.startswith(LANGUAGE) else Guard(package, restorable=bool(snapshot))),
            book=book, recorder=Recorder(scratch.run(run_id)),
            quiet=QuietWindow(ctx.settings.quiet_seconds),
            app=ctx.app, platform=ctx.platform, record=record,
            max_moves_per_journey=ctx.settings.max_moves_per_journey,
            max_free_moves=0,                        # only the named journeys, no looking around
            should_stop=ctx.stop_requested, settle_seconds=ctx.settings.settle_seconds,
            view=view, probes=tuple(m.probe for m in owners if m.probe is not None),
            fixed_list=True, replayer=replayer,      # and nothing is added to the list
            # the agent switches an app's own theme only where it can see the screen and
            # may press what it needs: not by ear, not under the strict guard of a
            # walk in another language
            theme="" if view is not None or kind.startswith(LANGUAGE) else theme)
        try:
            with ExitStack() as put_back:            # the phone is put back whatever happens
                for condition in conditions:
                    put_back.enter_context(applied(phone, condition))
                explorer.run()
        finally:
            if replayer is not None:
                record.extra["replayed_moves"] = replayer.replayed
                Recorder(scratch.run(run_id)).save_run(record)
            builder.save_walk(scratch.run(run_id), read_book(scratch) or {"journeys": []})


def save_snapshot(name: str, serial: str = "", device: AndroidDevice | None = None) -> None:
    """Save the emulator as it is now, for walks to start from."""
    phone = device or AndroidDevice(serial=serial)
    try:
        phone.save_snapshot(name)
    finally:
        phone.close()


def snapshots(serial: str = "", device: AndroidDevice | None = None) -> list[str]:
    """The emulator's saved snapshots."""
    phone = device or AndroidDevice(serial=serial)
    try:
        return phone.snapshots()
    finally:
        phone.close()


def lessons(ctx: Context, run_id: str = "", llm: LLM | None = None) -> Reflection:
    """Look at a run's own records for what they say about journey itself, and file each
    suggestion for a person to decide on. Nothing is changed in journey here.

    Only suggestions that would help on any app are filed. One that names the app that
    was tested is about that app; it comes back in `left_out` and is not filed."""
    run_space = ctx.space.run(run_id) if run_id else ctx.space.latest_run()
    if run_space is None:
        raise ConfigError(f"no run yet: `journey explore {ctx.app.id}` first")
    signals = collect(read_book(ctx.space), read_steps(run_space),
                      read_events(ctx.space, 5000))
    sighting = {"app": ctx.app.id, "platform": ctx.platform.value,
                "run_id": run_space.root.name,
                "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    found = reflect(llm or ctx.llm(), ctx.app.name, signals, sighting,
                    own=(ctx.app.android_package, ctx.app.ios_bundle))
    book = LessonBook(ctx.workspace.lessons)
    return Reflection([book.file(lesson) for lesson in found.lessons], found.left_out)


def finish_run(ctx: Context, run_id: str) -> Coverage | None:
    """Coverage and the report for a run (also usable on a run that was interrupted)."""
    run_space = ctx.space.run(run_id)
    coverage = None
    if ctx.space.source.exists():
        source = SourceMap.from_dict(json.loads(ctx.space.source.read_text(encoding="utf-8")))
        coverage = measure(source, seen_from_steps(read_steps(run_space)))
        write_json(run_space.coverage, coverage.to_dict())
    write_report(run_space.report, app_state(ctx.workspace, ctx.app, ctx.platform))
    return coverage
