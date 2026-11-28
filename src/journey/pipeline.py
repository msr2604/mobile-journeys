"""The three stages, wired. This is the composition root: the one place that builds real
adapters (the Claude Code model, the adb device) and hands them to the stage logic, which
only knows the interfaces.

    research(app)  ->  book.json            journeys from public information
    analyze(app)   ->  source.json          screens and paths in the code
    explore(app)   ->  runs/<id>/           the walk: screenshots, steps, coverage, report
    lessons(app)   ->  lessons.json         what the run suggests changing in journey itself
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from journey import access
from journey.book import BookStore, read_book, read_events, write_json
from journey.catalog import App, Platform
from journey.config import Settings
from journey.coverage import Coverage, measure, seen_from_steps
from journey.device import AndroidDevice
from journey.device.conditions import DARK, HIGH_CONTRAST, LARGE_TEXT, applied
from journey.errors import ConfigError, JourneyError
from journey.explore import (
    Explorer,
    ExploreResult,
    Probe,
    Recorder,
    RunRecord,
    Verifier,
    read_steps,
)
from journey.explore import prompts as explore_prompts
from journey.explore.view import Look
from journey.lessons import Lesson, LessonBook, collect, reflect
from journey.live import app_state
from journey.llm import LLM, AnthropicAPILLM, ClaudeCodeLLM
from journey.motion import watch
from journey.report import write_report
from journey.research import Researcher, ResearchResult
from journey.research.sources import SourceChecker
from journey.safety import Guard
from journey.screen import Observation
from journey.screenreader import ByEar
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


# How each live accessibility walk is made: (the check its result is filed under, the
# phone setting it is made under, whether the agent perceives by ear, the probes it runs).
LIVE_WALKS = {
    "blind": (access.BLIND, None, True, ()),
    "large-text": (access.LARGE_TEXT, LARGE_TEXT, False, ()),
    "dark": (access.DARK, DARK, False, ()),
    "high-contrast": (access.HIGH_CONTRAST, HIGH_CONTRAST, False, ()),
    "motion": (access.MOTION, None, False, ("motion",)),
}


def _probe_motion(look: Look, obs: Observation) -> dict[str, Any]:
    """Watch the screen for a few seconds without touching it."""
    return {"motion": watch(look).to_dict()}


# A probe only looks: it is handed a way to look, not the phone (journey.explore.view).
PROBES: dict[str, Probe] = {"motion": _probe_motion}


def live_walk(ctx: Context, mode: str, journey_ids: tuple[str, ...] = (), serial: str = "",
              llm: LLM | None = None, device: AndroidDevice | None = None,
              say: Callable[[str], None] = lambda line: None) -> dict[str, Any]:
    """Walk journeys again under one accessibility condition and record what happened.

    `mode`: "blind" (the agent gets only what a screen reader says), "large-text", "dark",
    "high-contrast" (the phone is set that way for the walk and put back afterwards), or
    "motion" (each new screen is watched for movement). `journey_ids`: which
    journeys (default: every journey the last ordinary walk completed).

    The walk runs on a scratch copy of the journey list in its own folder, so the real
    list, its statuses and its runs are not touched. Only `access.json` is written."""
    if mode not in LIVE_WALKS:
        raise ConfigError(f"unknown walk {mode!r}; known: {', '.join(LIVE_WALKS)}")
    if ctx.platform is not Platform.ANDROID:
        raise ConfigError("live accessibility walks drive Android today")
    main = read_book(ctx.space)
    if main is None:
        raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")
    wanted = set(journey_ids)
    chosen = [j for j in main["journeys"]
              if (j["id"] in wanted if wanted else j.get("status") == "completed")]
    unknown = wanted - {j["id"] for j in chosen}
    if unknown:
        raise ConfigError(f"unknown journeys: {', '.join(sorted(unknown))}")
    if not chosen:
        raise ConfigError("no journey to walk: none is completed yet, and none was named")
    ctx.clear_stop()
    with BookStore(ctx.space) as real:           # one walk at a time on this app's phone:
        real.open(ctx.app.id, ctx.platform.value)    # an ordinary run holds the same lock
        return _walk_under(ctx, mode, chosen, main, serial, llm, device, say)


def _walk_under(ctx: Context, mode: str, chosen: list[dict[str, Any]], main: dict[str, Any],
                serial: str, llm: LLM | None, device: AndroidDevice | None,
                say: Callable[[str], None]) -> dict[str, Any]:
    check, condition, by_ear, probe_names = LIVE_WALKS[mode]
    scratch = ctx.space.condition(mode)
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
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    with BookStore(scratch) as store:
        book = store.open(ctx.app.id, ctx.platform.value)
        record = RunRecord(run_id=run_id, app=ctx.app.id, platform=ctx.platform.value,
                           model=ctx.settings.model, effort=ctx.settings.explore_effort,
                           prompt_version=explore_prompts.VERSION, device=phone.serial,
                           app_version=phone.app_version(package),
                           extra={"accessibility_walk": mode})
        explorer = Explorer(
            llm=llm or ctx.llm(ctx.settings.explore_effort), device=phone,
            verifier=Verifier(llm or ctx.llm()), guard=Guard(package), book=book,
            recorder=Recorder(scratch.run(run_id)), quiet=QuietWindow(ctx.settings.quiet_seconds),
            app=ctx.app, platform=ctx.platform, record=record,
            max_moves_per_journey=ctx.settings.max_moves_per_journey,
            max_free_moves=0,                        # only the named journeys, no looking around
            should_stop=ctx.stop_requested, settle_seconds=ctx.settings.settle_seconds,
            view=ByEar() if by_ear else None,
            probes=tuple(PROBES[name] for name in probe_names),
            fixed_list=True)                         # and nothing is added to the list
        try:
            if condition is not None:
                with applied(phone, condition):      # the phone is put back whatever happens
                    explorer.run()
            else:
                explorer.run()
        finally:
            phone.close()
    walked = read_book(scratch) or {"journeys": []}
    checker = llm or ctx.llm(ctx.settings.access_effort)
    if check in access.LIVE:
        return access.record_live(ctx.space, check, scratch.run(run_id), walked, checker, say)
    return access.check_run(ctx.space, scratch.run(run_id), walked, checker, only=(check,),
                            say=say)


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
