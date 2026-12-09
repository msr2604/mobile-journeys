"""What a stopped, damaged or misplaced workspace does: a stop is kept, a broken file is
named, a command finds its workspace from a sub-folder, numbers in settings are checked."""

import argparse
import calendar
import dataclasses
import json
import math
import os
import time
from pathlib import Path
from typing import Any

import pytest
from journey_core.errors import ConfigError, JourneyError
from journey_core.llm import Request
from journey_core.testing import FakeClock, FakeLLM
from journey_core.workspace import Workspace
from journey_finder.sources import SourceChecker

from journey import cli, pipeline
from journey.activity import phone_in_use, running
from journey.catalog import Platform, find_app
from journey.config import Settings, find_home, load_settings
from journey.scorecard import Scorecard, markdown
from journey.scorecard.card import Row
from journey.telemetry.redact import scrub


def context(home: Path) -> pipeline.Context:
    return pipeline.Context(Settings(home=home, quiet_seconds=1), Workspace(home),
                            find_app("wikipedia"), Platform.ANDROID)


def researched(home: Path) -> pipeline.Context:
    """An app with one journey on its list, as research leaves it."""
    asked: list[str] = []

    def answer(request: Request) -> dict[str, Any]:
        first = request.web and not asked
        asked.append("x")
        return {"summary": "", "ops": [{
            "op": "add", "id": "", "name": "Search and read", "goal": "find things",
            "steps": ["search", "read"], "importance": 0.9, "needs_account": False,
            "reason": "help page", "sources": ["https://example.org"]}] if first else []}

    ctx = context(home)
    pipeline.research(ctx, llm=FakeLLM(answer, FakeClock()),
                      checker=SourceChecker(fetch=lambda url: None))
    return ctx


class NoPhone:
    """A phone the test never expects to be reached."""
    serial = "emulator-5554"

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the phone was used ({name}) after a stop")


# ---- a stop is kept ---------------------------------------------------------------------
def test_a_stop_asked_before_the_walk_began_means_nothing_is_walked(tmp_path: Path) -> None:
    """A stop asked while the command was still in an earlier stage (counting the source)
    is not cleared away by the walk: the walk ends before the phone is touched."""
    ctx = dataclasses.replace(researched(tmp_path), began=time.time() - 5)
    # the command began before the stop was asked
    (ctx.space.root / "stop").write_text("stop\n")
    done = pipeline.explore(ctx, device=NoPhone())          # type: ignore[arg-type]
    assert (done.moves, done.stopped) == (0, pipeline.STOPPED_BY_PERSON)


def test_a_stop_left_from_an_earlier_command_is_cleared(tmp_path: Path) -> None:
    ctx = researched(tmp_path)
    stop = ctx.space.root / "stop"
    stop.write_text("stop\n")
    old = time.time() - 600
    os.utime(stop, (old, old))
    with pytest.raises(AssertionError, match="the phone was used"):
        pipeline.explore(ctx, device=NoPhone())             # type: ignore[arg-type]
    assert not stop.exists()


# ---- a damaged source map ---------------------------------------------------------------
@pytest.mark.parametrize("damage", ["{not json", '{"screens": 3}', "[]"])
def test_a_damaged_source_map_still_gives_the_run_its_report(tmp_path: Path,
                                                             damage: str) -> None:
    ctx = researched(tmp_path)
    ctx.space.source.parent.mkdir(parents=True, exist_ok=True)
    ctx.space.source.write_text(damage)
    run = ctx.space.run("r1")
    run.root.mkdir(parents=True)
    assert pipeline.finish_run(ctx, "r1") is None             # no coverage, and no crash
    assert run.report.exists()
    with pytest.raises(ConfigError, match="journey analyze wikipedia"):
        pipeline.read_source(ctx)


# ---- where the workspace is -------------------------------------------------------------
def test_the_workspace_is_found_from_a_sub_folder(tmp_path: Path) -> None:
    (tmp_path / "workspace" / "apps").mkdir(parents=True)
    deep = tmp_path / "src" / "journey"
    deep.mkdir(parents=True)
    assert find_home(deep) == tmp_path / "workspace"
    # a folder holding only telemetry is not a workspace: that is what a command run from
    # the wrong folder used to leave behind
    (deep / "workspace" / "telemetry").mkdir(parents=True)
    assert find_home(deep) == tmp_path / "workspace"


def test_with_no_workspace_above_a_new_one_is_in_the_current_folder(tmp_path: Path) -> None:
    assert find_home(tmp_path) == tmp_path.resolve() / "workspace"
    assert find_home(tmp_path).is_absolute()
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "apps.toml").write_text("")
    assert find_home(tmp_path / "workspace") == tmp_path.resolve() / "workspace"


def test_journey_home_wins_and_is_kept_absolute(monkeypatch: pytest.MonkeyPatch,
                                                tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    assert load_settings({"JOURNEY_HOME": "here"}).home == tmp_path / "here"
    assert load_settings({}).home == tmp_path.resolve() / "workspace"


def test_serve_says_when_its_workspace_does_not_exist(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    served: list[Path] = []
    monkeypatch.setattr(cli, "serve", lambda workspace, *a: served.append(workspace.home))
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "missing"))
    assert cli.main(["serve"]) == 0
    assert "does not exist yet" in capsys.readouterr().err
    assert served == [tmp_path / "missing"]


# ---- settings ---------------------------------------------------------------------------
@pytest.mark.parametrize(("name", "value"), [
    ("JOURNEY_QUIET_SECONDS", "nan"), ("JOURNEY_QUIET_SECONDS", "inf"),
    ("JOURNEY_QUIET_SECONDS", "0"), ("JOURNEY_SETTLE_SECONDS", "-1"),
    ("JOURNEY_SETTLE_SECONDS", "nan"), ("JOURNEY_MAX_MOVES", "0"),
    ("JOURNEY_MAX_FREE_MOVES", "-1"), ("JOURNEY_IMAGE_SIDE", "-5"),
    ("JOURNEY_RESEARCH_PARALLEL", "0")])
def test_a_time_or_a_limit_that_cannot_work_is_refused(name: str, value: str) -> None:
    with pytest.raises(ConfigError):
        load_settings({name: value})


def test_zero_is_fine_where_zero_means_none() -> None:
    settings = load_settings({"JOURNEY_SETTLE_SECONDS": "0", "JOURNEY_MAX_FREE_MOVES": "0"})
    assert settings.settle_seconds == 0
    assert math.isfinite(settings.quiet_seconds)


# ---- a snapshot while the phone is in use -----------------------------------------------
def test_a_snapshot_is_not_taken_while_a_walk_is_running(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    saved: list[str] = []
    monkeypatch.setattr(pipeline, "save_snapshot", lambda name, serial: saved.append(name))
    space = Workspace(tmp_path).app(find_app("wikipedia"), Platform.ANDROID)
    assert phone_in_use(tmp_path) is None
    with running(space, "explore", "Walk of the app"):
        assert phone_in_use(tmp_path) == "explore of wikipedia"
        assert cli.main(["snapshot", "save", "clean"]) == 2
    assert saved == []
    with running(space, "research", "Research"):            # research never uses the phone
        assert cli.main(["snapshot", "save", "clean"]) == 0
    assert saved == ["clean"]


def test_snapshot_refusal_is_a_clear_error(monkeypatch: pytest.MonkeyPatch,
                                           tmp_path: Path) -> None:
    monkeypatch.setattr("journey.cli.phone_in_use", lambda home: "run of wikipedia")
    with pytest.raises(JourneyError, match="run of wikipedia is still running"):
        cli._snapshot(Settings(home=tmp_path), Workspace(tmp_path),
                      argparse.Namespace(action="save", name="clean", serial=""))


# ---- telemetry --------------------------------------------------------------------------
def test_a_walk_that_failed_early_does_not_report_the_last_run(tmp_path: Path) -> None:
    ctx = researched(tmp_path)
    run = ctx.space.run("r1")
    run.root.mkdir(parents=True)
    run.meta.write_text(json.dumps({"started_at": "2026-01-01T00:00:00Z", "moves": 3}))
    assert pipeline.run_summary(ctx, "explore", "app") is not None
    assert pipeline.run_summary(ctx, "explore", "app", since=time.time()) is None
    began = time.strptime("2026-01-01T00:00:00Z", "%Y-%m-%dT%H:%M:%SZ")
    since = calendar.timegm(began)
    assert pipeline.run_summary(ctx, "explore", "app", since=since) is not None


@pytest.mark.parametrize("model", ["claude-sonnet-4-5-20250929", "claude-opus-5-5",
                                   "claude-haiku-4-5"])
def test_a_models_name_is_kept_whole(model: str) -> None:
    assert scrub(f"model {model} ran") == f"model {model} ran"
    assert scrub("call 555-123-4567 now") == "call [number] now"


def test_a_scorecard_row_stays_on_one_line() -> None:
    row = Row("1.4.3", "Contrast", "AA", "Text can\nbe read", "fails", findings=1,
              failing=1, journeys=1, examples=["faint | grey\non white"])
    table = markdown(Scorecard([row], ("colours",)))
    line = next(x for x in table.splitlines() if x.startswith("| 1.4.3"))
    assert "Text can be read" in line
    assert "faint / grey on white" in line
    assert line.count("|") == 8
