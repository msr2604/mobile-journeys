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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from journey import builder, modules
from journey.book import BookStore, read_book, read_events, write_json
from journey.catalog import App, Platform
from journey.config import Settings
from journey.coverage import Coverage, measure, seen_from_steps
from journey.device import AndroidDevice
from journey.device.conditions import (
    DARK,
    HIGH_CONTRAST,
    LARGE_TEXT,
    Condition,
    applied,
    language,
)
from journey.errors import ConfigError, DeviceError, JourneyError
from journey.explore import (
    Explorer,
    ExploreResult,
    Recorder,
    RunRecord,
    Verifier,
    read_steps,
)
from journey.explore import prompts as explore_prompts
from journey.lessons import Lesson, LessonBook, collect, reflect
from journey.live import app_state
from journey.llm import LLM, AnthropicAPILLM, ClaudeCodeLLM
from journey.module import PLAIN, Tools
from journey.report import write_report
from journey.research import Researcher, ResearchResult
from journey.research.sources import SourceChecker
from journey.safety import Guard
from journey.safety.known import KnownPresses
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
        return researcher.run(ctx.app, ctx.platform)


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
    with BookStore(ctx.space) as store:
        book = store.open(ctx.app.id, ctx.platform.value)
        if not book.journeys:
            raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")
        ctx.clear_stop()
        if rewalk:
            book.reset_walks("journey", everything=True)
        package = ctx.app.package(ctx.platform)
        phone = device or AndroidDevice(serial=serial)
        if snapshot:
            log.info("loading emulator snapshot %s", snapshot)
            phone.load_snapshot(snapshot)
        if not phone.installed(package):
            raise ConfigError(f"{package} is not installed on {phone.serial}")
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
            settle_seconds=ctx.settings.settle_seconds)
        try:
            result = explorer.run()
        finally:
            phone.close()                # stops the screen helper, removes its files
    finish_run(ctx, run_id)
    try:                                 # best effort: a run is complete without its lessons
        lessons(ctx, run_id)
    except JourneyError as err:
        log.warning("no lessons from this run: %s", err)
    return result


# The phone settings a walk can be made under, by the walk's name. A walk named
# "language=fr" sets the app's language. A walk no setting is named for ("by-ear",
# "motion") is one a module brings its own equipment to: a way of perceiving, or a probe.
SETTINGS: dict[str, Condition] = {"large-text": LARGE_TEXT, "dark": DARK,
                                  "high-contrast": HIGH_CONTRAST}
LANGUAGE = "language="
NO_IDS = ("this app's screens have no ids to tell controls apart by, so a walk in another language "
          "cannot be kept safe (the guard cannot read the words); judge single screenshots "
          "instead: `journey use localization --png FILE --language CODE`")


def build(ctx: Context, picked: Sequence[modules.Pick], journey_ids: Sequence[str] = (),
          serial: str = "", rewalk: bool = False, walk: bool = True, llm: LLM | None = None,
          device: AndroidDevice | None = None,
          say: Callable[[str], None] = lambda line: None) -> dict[str, Any]:
    """Run the picked modules on the named journeys (default: every completed journey).

    A module judges what a walk saved. Walks that are missing are made first, on the
    phone (`walk=False`: never; modules whose walk is missing say "not checked"). `rewalk`
    makes every needed walk again. Only `results.json` and the scratch walks are written;
    the journey list and its runs are not touched."""
    book = read_book(ctx.space)
    if book is None:
        raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")

    def walker(kind: str, ids: Sequence[str], known: frozenset[str]) -> Mapping[str, str]:
        return walk_for_modules(ctx, kind, ids, known, serial, llm, device)

    tools = Tools(llm or ctx.llm(ctx.settings.access_effort))
    return builder.build(ctx.space, book, picked, modules.rules(), tools, journey_ids,
                         walker if walk else None, rewalk, say)


def walk_for_modules(ctx: Context, kind: str, journey_ids: Sequence[str],
                     known: frozenset[str] = frozenset(), serial: str = "",
                     llm: LLM | None = None,
                     device: AndroidDevice | None = None) -> dict[str, str]:
    """Walk journeys again, the way `kind` names, and save the walk for modules to judge.

    `kind`: "plain"; a phone setting ("large-text", "dark", "high-contrast": the phone is
    set that way for the walk and put back afterwards); "language=fr" (the app is set to
    that language and put back; `known` is then the only controls that may be pressed);
    or a walk a module brings equipment to ("by-ear": the agent gets only what a screen
    reader says; "motion": each new screen is watched).

    The walk runs on a scratch copy of the journey list in its own folder, so the real
    list, its statuses and its runs are not touched. Returns, for each journey that was
    not walked, why."""
    if ctx.platform is not Platform.ANDROID:
        raise ConfigError("walks drive Android today")
    owners = [m for m in modules.ALL if m.walk == kind and (m.view or m.probe)]
    if kind != PLAIN and kind not in SETTINGS and not kind.startswith(LANGUAGE) and not owners:
        raise ConfigError(f"unknown walk {kind!r}; known: plain, {', '.join(SETTINGS)}, "
                          f"{LANGUAGE}CODE, "
                          + ", ".join(m.walk for m in modules.ALL if m.view or m.probe))
    main = read_book(ctx.space)
    if main is None:
        raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")
    chosen = builder.journeys_of(main, journey_ids)
    if kind.startswith(LANGUAGE) and not known:
        return {j["id"]: NO_IDS for j in chosen}
    ctx.clear_stop()
    with BookStore(ctx.space) as real:           # one walk at a time on this app's phone:
        real.open(ctx.app.id, ctx.platform.value)    # an ordinary run holds the same lock
        _walk(ctx, kind, chosen, main, known, serial, llm, device)
    return {}


def _walk(ctx: Context, kind: str, chosen: list[dict[str, Any]], main: dict[str, Any],
          known: frozenset[str], serial: str, llm: LLM | None,
          device: AndroidDevice | None) -> None:
    scratch = ctx.space.walk(kind)
    scratch.root.mkdir(parents=True, exist_ok=True)
    reset = {"status": "proposed", "shots": [], "run_id": "", "outcome": "", "check": "",
             "stopped_by": ""}
    write_json(scratch.book, {**main, "journeys": [{**j, **reset} for j in chosen],
                              "phase": "", "phase_detail": ""})
    scratch.events.unlink(missing_ok=True)
    package = ctx.app.package(ctx.platform)
    phone = device or AndroidDevice(serial=serial)
    if not phone.installed(package):
        raise ConfigError(f"{package} is not installed on {phone.serial}")
    try:
        condition = (language(kind.removeprefix(LANGUAGE), package)
                     if kind.startswith(LANGUAGE) else SETTINGS.get(kind))
    except DeviceError as err:
        raise ConfigError(str(err)) from err
    owners = [m for m in modules.ALL if m.walk == kind]
    view = next((m.view for m in owners if m.view is not None), None)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    with BookStore(scratch) as store:
        book = store.open(ctx.app.id, ctx.platform.value)
        record = RunRecord(run_id=run_id, app=ctx.app.id, platform=ctx.platform.value,
                           model=ctx.settings.model, effort=ctx.settings.explore_effort,
                           prompt_version=explore_prompts.VERSION, device=phone.serial,
                           app_version=phone.app_version(package),
                           extra={"walk": kind})
        explorer = Explorer(
            llm=llm or ctx.llm(ctx.settings.explore_effort), device=phone,
            verifier=Verifier(llm or ctx.llm()),
            # in another language the guard cannot read the words: only known controls
            guard=(KnownPresses(package, known) if kind.startswith(LANGUAGE)
                   else Guard(package)),
            book=book, recorder=Recorder(scratch.run(run_id)),
            quiet=QuietWindow(ctx.settings.quiet_seconds),
            app=ctx.app, platform=ctx.platform, record=record,
            max_moves_per_journey=ctx.settings.max_moves_per_journey,
            max_free_moves=0,                        # only the named journeys, no looking around
            should_stop=ctx.stop_requested, settle_seconds=ctx.settings.settle_seconds,
            view=view, probes=tuple(m.probe for m in owners if m.probe is not None),
            fixed_list=True)                         # and nothing is added to the list
        try:
            if condition is not None:
                with applied(phone, condition):      # the phone is put back whatever happens
                    explorer.run()
            else:
                explorer.run()
        finally:
            phone.close()
            builder.save_walk(scratch.run(run_id), read_book(scratch) or {"journeys": []})


def lessons(ctx: Context, run_id: str = "", llm: LLM | None = None) -> list[Lesson]:
    """Look at a run's own records for what they say about journey itself, and file each
    suggestion for a person to decide on. Nothing is changed in journey here."""
    run_space = ctx.space.run(run_id) if run_id else ctx.space.latest_run()
    if run_space is None:
        raise ConfigError(f"no run yet: `journey explore {ctx.app.id}` first")
    signals = collect(read_book(ctx.space), read_steps(run_space),
                      read_events(ctx.space, 5000))
    sighting = {"app": ctx.app.id, "platform": ctx.platform.value,
                "run_id": run_space.root.name,
                "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    found = reflect(llm or ctx.llm(), ctx.app.name, signals, sighting)
    book = LessonBook(ctx.workspace.lessons)
    return [book.file(lesson) for lesson in found]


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
