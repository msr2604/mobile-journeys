"""The command line, the catalog, settings and the pipeline wiring."""

import argparse
from pathlib import Path
from typing import Any

import pytest
from journey_core.errors import ConfigError
from journey_core.llm import Request
from journey_core.testing import FakeClock, FakeLLM
from journey_core.workspace import Workspace
from journey_finder.sources import SourceChecker

from journey import cli, doctor, pipeline
from journey.activity import running
from journey.catalog import Platform, all_apps, find_app
from journey.config import Settings, load_settings


def test_the_catalog_has_the_six_starting_apps() -> None:
    apps = all_apps()
    assert len(apps) == 6
    assert apps[0].id == "wikipedia"
    assert len({a.id for a in apps}) == 6
    assert all(a.android_package and a.ios_bundle and a.android_repo for a in apps)


@pytest.mark.parametrize("key", ["wikipedia", "Wikipedia", "org.wikipedia",
                                 "org.wikimedia.wikipedia"])
def test_an_app_is_found_by_id_name_package_or_bundle(key: str) -> None:
    assert find_app(key).id == "wikipedia"


def test_an_unknown_app_names_the_known_ones() -> None:
    with pytest.raises(ConfigError, match="known apps: wikipedia"):
        find_app("tiktok")


def test_defaults_are_opus_at_high_effort_and_a_two_minute_quiet_rule() -> None:
    settings = load_settings({})
    assert settings.model == "claude-opus-5-5"
    assert settings.effort == "high"
    assert settings.explore_effort == "medium"
    assert settings.quiet_seconds == 120


def test_settings_come_from_the_environment_and_are_checked() -> None:
    settings = load_settings({"JOURNEY_HOME": "/tmp/j", "JOURNEY_EFFORT": "medium",
                              "JOURNEY_QUIET_SECONDS": "30"})
    assert settings.home == Path("/tmp/j")
    assert settings.quiet_seconds == 30
    with pytest.raises(ConfigError):
        load_settings({"JOURNEY_EFFORT": "extreme"})
    with pytest.raises(ConfigError):
        load_settings({"JOURNEY_QUIET_SECONDS": "soon"})


def test_apps_command_lists_the_catalog(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["apps"]) == 0
    out = capsys.readouterr().out
    assert "wikipedia" in out
    assert "open-food-facts" in out


def test_errors_are_one_clear_line_not_a_traceback(
        capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    assert cli.main(["status", "tiktok"]) == 2
    assert "unknown app" in capsys.readouterr().err
    assert cli.main(["report", "wikipedia"]) == 2
    assert "no run yet" in capsys.readouterr().err


def test_status_and_stop_work_on_an_empty_workspace(
        capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    assert cli.main(["status", "wikipedia"]) == 0
    assert "no journeys yet" in capsys.readouterr().out
    assert cli.main(["stop", "wikipedia"]) == 0
    # nothing runs: no request is left lying, to stop the next command as it begins
    assert "nothing is running" in capsys.readouterr().out
    assert not (tmp_path / "apps/wikipedia/android/stop").exists()
    space = Workspace(tmp_path).app(find_app("wikipedia"), Platform.ANDROID)
    with running(space, "explore", "Walk of the app"):
        assert cli.main(["stop", "wikipedia"]) == 0
    assert "asked the running stage to stop" in capsys.readouterr().out
    assert (tmp_path / "apps/wikipedia/android/stop").exists()


def context(tmp_path: Path) -> pipeline.Context:
    return pipeline.Context(Settings(home=tmp_path, quiet_seconds=1), Workspace(tmp_path),
                            find_app("wikipedia"), Platform.ANDROID)


def test_research_writes_the_book_the_explorer_starts_from(tmp_path: Path) -> None:
    clock = FakeClock()
    done: set[str] = set()

    def answer(request: Request) -> dict[str, Any]:
        first = request.web and not done
        done.add("x")
        return {"summary": "", "ops": [{
            "op": "add", "id": "", "name": "Search and read", "goal": "find things",
            "steps": ["search", "read"], "importance": 0.9, "needs_account": False,
            "reason": "help page", "sources": ["https://example.org"]}] if first else []}

    ctx = context(tmp_path)
    offline = SourceChecker(fetch=lambda url: None)          # tests never touch the network
    result = pipeline.research(ctx, llm=FakeLLM(answer, clock), checker=offline)
    assert result.journeys == 1
    assert ctx.space.book.exists()
    assert not ctx.stop_requested()


def test_a_stop_request_ends_research_after_the_current_round(tmp_path: Path) -> None:
    ctx = context(tmp_path)

    def answer(request: Request) -> dict[str, Any]:
        (ctx.space.root / "stop").write_text("stop")
        return {"summary": "", "ops": []}

    offline = SourceChecker(fetch=lambda url: None)
    done = pipeline.research(ctx, llm=FakeLLM(answer), checker=offline)
    assert done.stopped == "stopped by a person"


def test_exploring_an_empty_list_goes_on_to_the_phone_and_no_language_capture_on_ios(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_phone(*_: Any) -> None:
        raise ConfigError("no phone here")

    monkeypatch.setattr(pipeline, "_phone", no_phone)
    with pytest.raises(ConfigError, match="no phone here"):
        pipeline.explore(context(tmp_path))
    with pytest.raises(ConfigError, match="journey status"):    # a named one must be listed
        pipeline.explore(context(tmp_path), journey_ids=("search",))
    ios = pipeline.Context(Settings(home=tmp_path), Workspace(tmp_path),
                           find_app("wikipedia"), Platform.IOS)
    with pytest.raises(ConfigError, match="restarts"):
        pipeline.explore(ios, capture=("dark", "language=fr"))
    with pytest.raises(ConfigError, match="no phone here"):     # dark is fine: on to the phone
        pipeline.explore(ios, capture=("dark", "large-text", "motion"))


def test_on_ios_the_second_pass_and_the_walk_by_ear_are_walked(tmp_path: Path) -> None:
    ios = pipeline.Context(Settings(home=tmp_path), Workspace(tmp_path),
                           find_app("wikipedia"), Platform.IOS)
    with pytest.raises(ConfigError, match="research"):    # allowed: on to the book
        pipeline.walk_for_modules(ios, "by-ear", ())
    with pytest.raises(ConfigError, match="restarts"):
        pipeline.walk_for_modules(ios, pipeline.CAPTURE, (), capture=("language=fr",))
    with pytest.raises(ConfigError, match="research"):    # allowed: on to the book
        pipeline.walk_for_modules(ios, pipeline.CAPTURE, (), capture=("dark",))


def test_every_command_the_parser_knows_has_a_handler() -> None:
    subcommands = next(a for a in cli.build_parser()._actions
                       if isinstance(a, argparse._SubParsersAction)).choices
    assert set(subcommands) == set(cli.WORKSPACE_COMMANDS) | set(cli.APP_COMMANDS)


# ---- how a command ends ---------------------------------------------------------------------
@pytest.mark.parametrize(("stopped", "code"), [
    ("no new journey for 120 s (rule: 120 s)", 0),
    ("stopped by a person", 0),
    ("paused: the plan's limit was reached", 3),
    ("the model or the phone failed 3 times in a row", 1),
    ("no answer from the model in 3 rounds in a row", 1),
])
def test_a_stage_that_did_not_finish_is_not_exit_zero(stopped: str, code: int) -> None:
    assert cli.exit_code(stopped) == code


def test_run_checks_the_phone_before_research_which_costs(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))

    def no_phone(*args: Any, **kwargs: Any) -> None:
        raise ConfigError("no emulator is running")

    def never(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("research ran before the phone was checked")

    monkeypatch.setattr(pipeline, "check_phone", no_phone)
    monkeypatch.setattr(pipeline, "research", never)
    assert cli.main(["run", "wikipedia"]) == 2
    assert "no emulator" in capsys.readouterr().err


def test_run_on_ios_checks_the_simulator_before_research(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    asked: list[str] = []

    def no_simulator(ctx: pipeline.Context, *args: Any, **kwargs: Any) -> None:
        asked.append(ctx.platform.value)
        raise ConfigError("need exactly one booted simulator")

    def never(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("research costs; it waits for a simulator that can walk")

    monkeypatch.setattr(pipeline, "research", never)
    monkeypatch.setattr(pipeline, "check_phone", no_simulator)
    assert cli.main(["run", "wikipedia", "--platform", "ios"]) == 2
    assert asked == ["ios"]


def test_a_paused_stage_ends_the_command_with_its_own_code(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    paused = argparse.Namespace(journeys=1, rounds=1, probes=1, stopped="paused: plan limit")
    monkeypatch.setattr(pipeline, "research", lambda ctx: paused)
    assert cli.main(["research", "wikipedia"]) == 3


def test_the_status_hint_names_the_platform_it_is_about(
        capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    assert cli.main(["status", "wikipedia", "--platform", "ios"]) == 0
    assert "journey research wikipedia --platform ios" in capsys.readouterr().out


def test_a_stop_during_research_ends_the_whole_run(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    """`journey stop` ends the command, not only the stage it was in: the walk on the
    emulator does not start after research was stopped. It is no failure either."""
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    stopped = argparse.Namespace(journeys=2, rounds=1, probes=2, stopped="stopped by a person")

    def never(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("nothing starts after a stop")

    monkeypatch.setattr(pipeline, "check_phone", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "research", lambda ctx: stopped)
    monkeypatch.setattr(pipeline, "analyze_source", never)      # not even the count
    monkeypatch.setattr(pipeline, "explore", never)
    monkeypatch.setattr(pipeline, "build", never)
    assert cli.main(["run", "wikipedia"]) == 0
    assert "walk: not started, because research was stopped" in capsys.readouterr().out
    assert cli.main(["build", "wikipedia", "--with", "research,source,walk,keys"]) == 0
    assert "a stage before the modules was stopped" in capsys.readouterr().out


def test_doctor_names_the_risk_of_an_account_on_the_phone(monkeypatch: pytest.MonkeyPatch) -> None:
    class Phone:
        serial = "emulator-5554"
        kinds: tuple[str, ...] = ("com.google",)

        def __init__(self, **_: Any) -> None:
            pass

        def accounts(self) -> tuple[str, ...]:
            return self.kinds

    monkeypatch.setattr(doctor, "find_adb", lambda: "adb")
    monkeypatch.setattr(doctor, "AndroidDevice", Phone)
    signed_in = doctor._signed_out()
    assert signed_in.ok                                   # a note, not a failure
    assert signed_in.note
    assert "an account" in signed_in.detail
    assert "com.google" in signed_in.detail
    assert "signs itself in" in signed_in.detail
    assert "refuse to delete or clear" in signed_in.detail    # what a walk really does
    assert "deletes there is real" not in signed_in.detail
    Phone.kinds = ()
    signed_out = doctor._signed_out()
    assert signed_out.ok
    assert not signed_out.note
    assert "no account" in signed_out.detail


def test_no_walk_leaves_out_the_walk_stage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))

    def never(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("the phone is not walked with --no-walk")

    monkeypatch.setattr(pipeline, "explore", never)
    assert cli.main(["build", "wikipedia", "--with", "walk", "--no-walk"]) == 0
    assert "--no-walk" in capsys.readouterr().out


def test_run_says_it_ran_no_accessibility_check_and_what_to_run_next(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "off")
    done = argparse.Namespace(journeys=3, rounds=1, probes=2, stopped="no new journey")
    walked = argparse.Namespace(moves=12, stopped="walked the named journeys")
    monkeypatch.setattr(pipeline, "check_phone", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "research", lambda ctx: done)
    monkeypatch.setattr(pipeline, "analyze_source", lambda *a, **k: argparse.Namespace(
        summary=lambda: {}, notes=[]))
    monkeypatch.setattr(cli, "_source_line", lambda summary: "source: counted")
    monkeypatch.setattr(pipeline, "explore", lambda *a, **k: walked)
    assert cli.main(["run", "wikipedia"]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert "accessibility checks have not been run" in last
    assert last.endswith("Next: journey build wikipedia")
    # and before anything is run: the help says it too
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    listed = " ".join(capsys.readouterr().out.split())
    assert "It does not run the accessibility checks: `journey build APP` does" in listed
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    assert "journey run wikipedia       # finds the journeys and walks them: no " \
           "accessibility checks yet" in readme
    assert "journey build wikipedia     # the accessibility checks" in readme
