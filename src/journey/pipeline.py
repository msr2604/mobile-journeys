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
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from journey.book import BookStore, read_book, read_events, write_json
from journey.catalog import App, Platform
from journey.config import Settings
from journey.coverage import Coverage, measure, seen_from_steps
from journey.device import AndroidDevice
from journey.errors import ConfigError, JourneyError
from journey.explore import Explorer, ExploreResult, Recorder, RunRecord, Verifier, read_steps
from journey.explore import prompts as explore_prompts
from journey.lessons import Lesson, LessonBook, collect, reflect
from journey.live import app_state
from journey.llm import LLM, AnthropicAPILLM, ClaudeCodeLLM
from journey.report import write_report
from journey.research import Researcher, ResearchResult
from journey.research.sources import SourceChecker
from journey.safety import Guard
from journey.source import SourceMap, analyze, commit_of, ensure_checkout
from journey.stopping import QuietWindow
from journey.workspace import AppSpace, Workspace

log = logging.getLogger(__name__)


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
        s = self.settings
        if s.backend == "api":
            return AnthropicAPILLM(s.model, effort or s.effort,
                                   image_max_side=s.model_image_side)
        return ClaudeCodeLLM(s.model, effort or s.effort, image_max_side=s.model_image_side)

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
