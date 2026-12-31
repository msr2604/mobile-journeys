"""Every journey of a walk starts afresh, so what one journey switched in the app (its
language, region, theme, sort order) does not carry into the next. The snapshot is loaded
once a walk; between journeys the app's data is cleared (the default) or the snapshot is
loaded again (`reset="snapshot"`). After a clear the app shows its first-launch screens
again: the model gets past them once, and the moves are followed as a recipe after."""

import argparse
import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from a11y_lens import modules
from journey_core.book import write_json
from journey_core.errors import ConfigError, DeviceError, NotRestoredError
from journey_core.llm import Request
from journey_core.testing import ONBOARDED, FakeLLM, FakePhone, FakeScreen, el
from journey_core.workspace import Workspace
from journey_walker.explore import mover, read_steps
from journey_walker.explore.agent import CLEAR_NOTE, NO_SNAPSHOT
from journey_walker.safety import Guard
from journey_walker.walk import restorer

from journey import cli, pipeline
from journey.catalog import Platform, find_app
from journey.config import Settings, load_settings
from walk_helpers import tap, turn

APP = find_app("wikipedia")
OWN = APP.android_package
BG = el(9, "", cls="android.widget.FrameLayout", clickable=False, bounds=(0, 0, 1080, 2400),
        package=OWN)
WALKING = "== The journey you are walking ==\n"
NOTIFY, CAMERA = "android.permission.POST_NOTIFICATIONS", "android.permission.CAMERA"


def button(index: int, label: str) -> Any:
    return el(index, label, package=OWN, resource_id=f"{OWN}:id/{label.lower()}")


def phone() -> FakePhone:
    """An app whose language can be switched, and kept: a restart does not undo it. Until
    its first-launch screens are done it opens on them: a welcome page, then a region to
    pick (an app setting onboarding sets)."""
    device = FakePhone([
        FakeScreen("home", [BG, button(0, "Language"), button(1, "Search")],
                   taps={"Language": "language", "Search": "search"}, foreground=OWN),
        FakeScreen("language", [BG, button(0, "Français")],
                   sets={"Français": ("language", "fr")}, foreground=OWN),
        FakeScreen("search", [BG, button(0, "Query")], foreground=OWN),
        FakeScreen("welcome", [BG, button(0, "Continue")], taps={"Continue": "region"},
                   sets={"Continue": (ONBOARDED, "yes")}, foreground=OWN),
        FakeScreen("news", [BG, button(0, "Skip")], taps={"Skip": "region"}, foreground=OWN),
        FakeScreen("region", [BG, button(0, "Seattle")], taps={"Seattle": "home"},
                   sets={"Seattle": ("region", "seattle")}, foreground=OWN),
    ], start="home", package=OWN, onboarding="welcome")
    device.reader = SimpleNamespace(name="fake reader")      # type: ignore[attr-defined]
    return device


def set_up(device: FakePhone) -> None:
    """The phone as a person left it for the snapshot: past the first-launch screens, a
    region picked, a setting no first-launch screen sets, and one permission granted."""
    device.prefs = {ONBOARDED: "yes", "region": "seattle", "units": "metric"}
    device.granted = {NOTIFY}


@pytest.fixture(autouse=True)
def no_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mover, "REPLAY_PACE_S", 0.0)       # replayed moves need no wait here


def context(tmp_path: Path, status: str = "proposed") -> pipeline.Context:
    ctx = pipeline.Context(Settings(home=tmp_path, quiet_seconds=1, max_free_moves=0,
                                    settle_seconds=0),
                           Workspace(tmp_path), APP, Platform.ANDROID)
    ctx.space.root.mkdir(parents=True)
    done = {"shots": [{"seq": 1, "file": "shots/0001.png", "screen": "Home",
                       "action": "tap"}], "run_id": "run-1", "outcome": "shown"} \
        if status == "completed" else {}
    write_json(ctx.space.book, {
        "app": APP.id, "platform": "android", "phase": "", "phase_detail": "",
        "journeys": [
            {"id": "french", "name": "Read in French", "goal": "the app in French",
             "steps": ["open Language", "pick Français"], "importance": 0.9,
             "origin": "research", "status": status, **done},
            {"id": "search", "name": "Search", "goal": "find an article",
             "steps": ["tap Search"], "importance": 0.5, "origin": "research",
             "status": status, **done}]})
    return ctx


def model(device: FakePhone, starts: dict[str, dict[str, Any]],
          asked: list[str] | None = None) -> FakeLLM:
    """Walks "french" by switching the app to French (and granting the camera on the way),
    gets past first-launch screens by pressing their one button, and notes the app's own
    settings and permissions as each journey begins. `asked`: the screens it was asked
    about while getting the app ready."""

    def answer(request: Request) -> dict[str, Any]:
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "shown"}
        if "review" in request.system:
            return {"findings": [], "summary": "fine"}
        if WALKING not in request.prompt:                    # getting ready, looks, lessons
            if asked is not None:
                asked.append(device.current)
            if device.current in ("welcome", "news", "region"):
                return turn(tap(1), screen=device.current)   # its one button
            return turn(state="completed", screen="Home")
        focus = request.prompt.split(WALKING)[1].split("]")[0].lstrip("[")
        starts.setdefault(focus, {**device.prefs, "granted": set(device.granted)})
        if focus == "french" and device.prefs.get("language") != "fr":
            device.granted.add(CAMERA)                        # granted in the journey
            return turn(tap(1), screen=device.current)        # Language, then Français
        return turn(state="completed", screen=device.current)

    return FakeLLM(answer)


def run_extra(ctx: pipeline.Context) -> dict[str, Any]:
    run = ctx.space.latest_run()
    assert run is not None
    extra: dict[str, Any] = json.loads(run.meta.read_text())["extra"]
    return extra


def test_a_setting_one_journey_switches_is_gone_after_the_apps_data_is_cleared(
        tmp_path: Path) -> None:
    ctx, device, starts = context(tmp_path), phone(), {}
    set_up(device)
    device.save_snapshot("clean")
    pipeline.explore(ctx, rewalk=True, llm=model(device, starts), device=device,
                     snapshot="clean")
    assert device.inputs.count("load clean") == 1             # once, at the walk's start
    assert "language" not in starts["search"]                 # not French for "search"
    assert starts["search"]["region"] == "seattle"            # onboarding set it again
    assert "units" not in starts["search"]                    # outside onboarding: lost
    run = ctx.space.latest_run()
    assert run is not None
    firsts = {s["journey_id"]: s for s in reversed(read_steps(run)) if s["journey_id"]}
    assert all(s["fresh_start"] and s["reopened"] for s in firsts.values())
    restores = run_extra(ctx)["restores"]
    assert restores["kind"] == "clear"
    assert restores["count"] >= 1                             # before "search" at least
    assert restores["note"] == CLEAR_NOTE
    assert "no_snapshot" not in run_extra(ctx)


def test_the_permissions_granted_at_the_start_are_granted_again_and_no_more(
        tmp_path: Path) -> None:
    ctx, device, starts = context(tmp_path), phone(), {}
    set_up(device)
    device.save_snapshot("clean")
    pipeline.explore(ctx, rewalk=True, llm=model(device, starts), device=device,
                     snapshot="clean")
    assert starts["french"]["granted"] == {NOTIFY}
    assert starts["search"]["granted"] == {NOTIFY}            # the camera "french" granted
    assert device.granted == {NOTIFY}                         # is denied again


def test_the_first_launch_screens_are_done_by_the_model_once_then_followed(
        tmp_path: Path) -> None:
    ctx, device, asked = context(tmp_path), phone(), []
    set_up(device)
    device.save_snapshot("clean")
    pipeline.explore(ctx, rewalk=True, llm=model(device, {}, asked), device=device,
                     snapshot="clean")
    clears = device.inputs.count(f"clear-data {OWN}")
    assert clears >= 2                                        # after the look, before "search"
    assert asked.count("welcome") == 1                        # the model, the first time only
    assert asked.count("region") == 1
    run = ctx.space.latest_run()
    assert run is not None
    replayed = [s for s in read_steps(run) if s["replayed"] and not s["journey_id"]]
    assert {s["screen"] for s in replayed} >= {"welcome", "region"}
    onboarding = run_extra(ctx)["onboarding"]
    assert onboarding["moves"] == 2
    assert onboarding["by_recipe"] >= 1


def test_a_first_launch_screen_the_recipe_does_not_know_goes_to_the_model(
        tmp_path: Path) -> None:
    ctx, device, asked = context(tmp_path), phone(), []
    set_up(device)
    device.save_snapshot("clean")
    walked = model(device, {}, asked)

    def answer(request: Request) -> dict[str, Any]:
        if WALKING in request.prompt and "[french]" in request.prompt:
            device.screens["welcome"].taps["Continue"] = "news"     # the app now shows more
        return walked.ask(request).data

    pipeline.explore(ctx, rewalk=True, llm=FakeLLM(answer), device=device, snapshot="clean")
    assert asked.count("news") == 1                           # the model, where it differs
    assert asked.count("welcome") == 1                        # ...and the recipe elsewhere
    assert device.prefs["region"] == "seattle"
    assert run_extra(ctx)["onboarding"]["moves"] == 3         # the recipe now has it too


def test_without_a_snapshot_each_journey_starts_from_cleared_data(tmp_path: Path) -> None:
    ctx, device, starts = context(tmp_path), phone(), {}
    set_up(device)
    pipeline.explore(ctx, rewalk=True, llm=model(device, starts), device=device)
    assert "language" not in starts["search"]                 # cleared, not carried
    assert not any(what.startswith("load") for what in device.inputs)
    run = ctx.space.latest_run()
    assert run is not None
    firsts = {s["journey_id"]: s for s in reversed(read_steps(run)) if s["journey_id"]}
    assert all(s["fresh_start"] for s in firsts.values())
    extra = run_extra(ctx)
    assert extra["no_snapshot"] == NO_SNAPSHOT
    assert extra["restores"]["kind"] == "clear"
    assert "not_fresh" not in extra


def test_walking_without_a_snapshot_prints_one_warning(tmp_path: Path, capsys: Any) -> None:
    ctx = context(tmp_path)
    cli._warn_without_snapshot(ctx, argparse.Namespace(snapshot=""))
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert NO_SNAPSHOT in err
    cli._warn_without_snapshot(ctx, argparse.Namespace(snapshot="clean"))
    assert capsys.readouterr().err == ""
    warned: list[str] = []
    done = context(tmp_path / "built", status="completed")
    pipeline.build(done, modules.picks("colours:dark"), llm=model(phone(), {}),
                   device=phone(), warn=warned.append)
    assert len(warned) == 1
    assert NO_SNAPSHOT in warned[0]


def test_with_reset_snapshot_every_journey_starts_from_the_snapshot_loaded_again(
        tmp_path: Path) -> None:
    ctx, device, starts = context(tmp_path), phone(), {}
    set_up(device)
    device.save_snapshot("clean")
    pipeline.explore(ctx, rewalk=True, llm=model(device, starts), device=device,
                     snapshot="clean", reset="snapshot")
    assert device.cleared_apps == []
    assert device.inputs.count("load clean") >= 2             # the start, and again
    assert starts["search"] == {**starts["french"], "granted": {NOTIFY}}
    assert starts["search"]["units"] == "metric"              # the snapshot keeps it all
    assert run_extra(ctx)["restores"]["kind"] == "snapshot"
    assert "note" not in run_extra(ctx)["restores"]


def test_the_second_pass_and_a_walk_by_ear_start_each_journey_from_the_snapshot(
        tmp_path: Path) -> None:
    ctx, device = context(tmp_path, status="completed"), phone()
    set_up(device)
    device.save_snapshot("clean")
    warned: list[str] = []
    pipeline.build(ctx, modules.picks("colours:dark"), llm=model(device, {}), device=device,
                   snapshot="clean", warn=warned.append, reset="snapshot")
    assert warned == []
    # the light walk and the second pass: each loads at its start and before its second
    # journey
    assert device.inputs.count("load clean") == 4
    for kind in ("light", "capture"):
        run = ctx.space.walk(kind).latest_run()
        assert run is not None
        assert json.loads(run.meta.read_text())["extra"]["restores"]["count"] == 1
    before = device.inputs.count("load clean")
    pipeline.walk_for_modules(ctx, "by-ear", ("french", "search"), llm=model(device, {}),
                              device=device, snapshot="clean", reset="snapshot")
    assert device.inputs.count("load clean") - before == 2
    run = ctx.space.walk("by-ear").latest_run()
    assert run is not None
    assert {s["journey_id"] for s in read_steps(run) if s["fresh_start"]} >= {"search"}


def test_walks_for_modules_clear_the_app_between_journeys_by_default(tmp_path: Path) -> None:
    ctx, device = context(tmp_path, status="completed"), phone()
    set_up(device)
    device.save_snapshot("clean")
    pipeline.build(ctx, modules.picks("colours:dark"), llm=model(device, {}), device=device,
                   snapshot="clean")
    assert device.inputs.count("load clean") == 2             # once a walk
    assert device.inputs.count(f"clear-data {OWN}") == 2      # before each second journey
    run = ctx.space.walk("capture").latest_run()
    assert run is not None
    assert json.loads(run.meta.read_text())["extra"]["restores"]["kind"] == "clear"


def test_only_the_app_under_test_is_ever_cleared(tmp_path: Path) -> None:
    ctx, device = context(tmp_path), phone()
    set_up(device)
    pipeline.explore(ctx, rewalk=True, llm=model(device, {}), device=device)
    assert device.cleared_apps
    assert set(device.cleared_apps) == {OWN}
    guard = Guard(OWN)
    assert guard.check_reset(OWN).ok
    assert not guard.check_reset("com.android.settings").ok
    assert not guard.check_reset("").ok
    other = restorer(device, "", "com.other.app", "clear", guard)
    with pytest.raises(NotRestoredError):
        other()
    assert "com.other.app" not in device.cleared_apps


@pytest.mark.parametrize("reset", ["clear", "snapshot"])
def test_the_walker_owns_how_an_app_is_put_back(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reset: str) -> None:
    """One owner for the reset. A second copy here would miss a safety fix made there."""
    asked: list[str] = []

    def owner(device: FakePhone, snapshot: str, package: str, kind: str,
              *more: Any) -> Callable[[], None]:
        asked.append(kind)
        return restorer(device, snapshot, package, kind, *more)

    monkeypatch.setattr(pipeline, "restorer", owner)
    ctx, device = context(tmp_path), phone()
    set_up(device)
    device.save_snapshot("clean")
    pipeline.explore(ctx, rewalk=True, llm=model(device, {}), device=device,
                     snapshot="clean", reset=reset)
    pipeline.walk_for_modules(ctx, "by-ear", ("search",), llm=model(device, {}),
                              device=device, snapshot="clean", reset=reset)
    assert asked == [reset, reset]


def test_the_reset_is_a_setting_and_a_flag() -> None:
    assert Settings().reset == "clear"
    assert load_settings({"JOURNEY_RESET": "snapshot"}).reset == "snapshot"
    with pytest.raises(ConfigError):
        load_settings({"JOURNEY_RESET": "wipe"})
    for command in ("explore", "run", "build"):
        args = cli.build_parser().parse_args([command, "wikipedia", "--reset", "snapshot"])
        assert args.reset == "snapshot"


def test_reopening_the_app_inside_a_journey_is_not_a_fresh_start(tmp_path: Path) -> None:
    """Only a start after a reset is fresh: the app reopened halfway (the agent's own
    restart) still has what the journey switched."""
    ctx, device = context(tmp_path), phone()
    set_up(device)
    device.save_snapshot("clean")
    asked: list[str] = []

    def answer(request: Request) -> dict[str, Any]:
        if WALKING not in request.prompt:
            if device.current in ("welcome", "region"):
                return turn(tap(1), screen=device.current)
            return turn(state="completed", screen="Home")
        asked.append(request.prompt)
        if len(asked) == 1:
            return turn({"type": "restart"}, screen="Home")
        return turn(state="completed", screen="Home")

    pipeline.explore(ctx, rewalk=True, llm=FakeLLM(answer), device=device, snapshot="clean")
    run = ctx.space.latest_run()
    assert run is not None
    french = [s for s in read_steps(run) if s["journey_id"] == "french"]
    assert french[0]["fresh_start"]
    assert french[0]["reopened"]
    assert french[1]["reopened"]
    assert not french[1]["fresh_start"]


@pytest.mark.parametrize("reset", ["snapshot", "clear"])
def test_a_phone_that_cannot_be_put_back_walks_nothing_more(tmp_path: Path, reset: str) -> None:
    ctx, device = context(tmp_path), phone()
    set_up(device)
    device.save_snapshot("clean")
    loads = 0
    load = device.load_snapshot

    def flaky(name: str) -> None:
        nonlocal loads
        loads += 1
        if loads > 2:                                         # the start, after the look
            raise NotRestoredError("the emulator did not come back")
        load(name)

    def broken(package: str, grant: tuple[str, ...] = ()) -> None:
        nonlocal loads
        loads += 1
        if loads > 2:                                         # the load, after the look
            raise NotRestoredError("pm clear failed")

    device.load_snapshot = flaky                              # type: ignore[method-assign]
    device.clear_app_data = broken                            # type: ignore[method-assign]
    result = pipeline.explore(ctx, rewalk=True, llm=model(device, {}), device=device,
                              snapshot="clean", reset=reset)
    where = "snapshot" if reset == "snapshot" else "app's cleared data"
    assert result.stopped.startswith(f"failed: the phone could not be put back to the {where}")
    book = json.loads(ctx.space.book.read_text())
    assert {j["id"]: j["status"] for j in book["journeys"]}["search"] == "proposed"


def test_a_phone_with_an_account_is_walked_with_one_warning_kept_with_the_run(
        tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    ctx, device = context(tmp_path), phone()
    set_up(device)
    device.signed_in = ("com.google",)
    with caplog.at_level("WARNING"):
        result = pipeline.explore(ctx, rewalk=True, llm=model(device, {}), device=device)
    assert not result.stopped.startswith("failed")          # it still walks
    warned = [r.getMessage() for r in caplog.records if "account" in r.getMessage()]
    assert len(warned) == 1
    assert "an app that signs itself in" in warned[0]
    accounts = run_extra(ctx)["accounts"]
    assert accounts["count"] == 1
    assert accounts["kinds"] == ["com.google"]
    assert "@" not in json.dumps(accounts)                    # kinds only, never names
    signed_out = context(tmp_path / "out")
    pipeline.explore(signed_out, rewalk=True, llm=model(phone(), {}), device=phone())
    assert "accounts" not in run_extra(signed_out)


def guards_made(monkeypatch: pytest.MonkeyPatch) -> list[Guard]:
    """Every guard the walks below are given."""
    made: list[Guard] = []
    make = pipeline.guard_for

    def keeping(*args: Any, **kwargs: Any) -> Guard:
        made.append(make(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(pipeline, "guard_for", keeping)
    return made


@pytest.mark.parametrize("unreadable", [False, True])
def test_a_walk_from_a_snapshot_says_once_why_it_will_not_delete(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
        unreadable: bool) -> None:
    """A phone with an account, or whose accounts cannot be read: the guard refuses
    deletes though there is a snapshot. The walk says why and keeps it in run.json, on
    the walk of the list and on a walk made for the modules."""
    made = guards_made(monkeypatch)
    ctx, device = context(tmp_path), phone()
    set_up(device)
    device.signed_in = ("com.google",)
    device.save_snapshot("clean")
    if unreadable:
        def no_answer() -> tuple[str, ...]:
            raise DeviceError("dumpsys account failed")
        device.accounts = no_answer                           # type: ignore[method-assign]
    with caplog.at_level("WARNING"):
        pipeline.explore(ctx, rewalk=True, llm=model(device, {}), device=device,
                         snapshot="clean")
    said = [r.getMessage() for r in caplog.records
            if r.getMessage() == pipeline.NOT_RESTORABLE]
    assert len(said) == 1
    assert "deleting and clearing are refused" in said[0]
    assert "save the snapshot with no account" in said[0]
    assert run_extra(ctx)["deletes"] == pipeline.NOT_RESTORABLE
    assert [g.restorable for g in made] == [False]
    pipeline.walk_for_modules(ctx, "by-ear", ("search",), llm=model(device, {}),
                              device=device, snapshot="clean")
    run = ctx.space.walk("by-ear").latest_run()
    assert run is not None
    assert json.loads(run.meta.read_text())["extra"]["deletes"] == pipeline.NOT_RESTORABLE
    assert [g.restorable for g in made] == [False, False]


def test_a_walk_that_may_delete_or_has_no_snapshot_says_nothing_about_deletes(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    made = guards_made(monkeypatch)
    ctx, device = context(tmp_path / "clean"), phone()
    set_up(device)
    device.save_snapshot("clean")                             # no account on the phone
    pipeline.explore(ctx, rewalk=True, llm=model(device, {}), device=device,
                     snapshot="clean")
    assert "deletes" not in run_extra(ctx)
    assert made[-1].restorable
    bare, signed_in = context(tmp_path / "bare"), phone()     # no snapshot: the guard's
    signed_in.signed_in = ("com.google",)                     # own words are true
    pipeline.explore(bare, rewalk=True, llm=model(signed_in, {}), device=signed_in)
    assert "deletes" not in run_extra(bare)
    assert not made[-1].restorable


def test_the_account_warning_no_longer_says_deletes_are_real() -> None:
    assert "deletes there is real" not in pipeline.SIGNED_IN
    assert "to delete or clear" in pipeline.SIGNED_IN


def french_by_the_phone(device: FakePhone, languages: list[str | None] | None = None) -> FakeLLM:
    """Walks "french" by setting the app's language as Android keeps it (which clearing
    the app's data leaves as it is), then says it is done. `languages`: the app's language
    each time "search" is walked."""
    plain = model(device, {})

    def answer(request: Request) -> dict[str, Any]:
        if WALKING + "[french]" in request.prompt:
            device.language = "fr"
        if WALKING + "[search]" in request.prompt and languages is not None:
            languages.append(device.language)
        return plain.ask(request).data

    return FakeLLM(answer)


def test_a_language_one_journey_set_is_set_back_before_the_next(tmp_path: Path) -> None:
    ctx, device = context(tmp_path), phone()
    set_up(device)
    languages: list[str | None] = []
    pipeline.explore(ctx, rewalk=True, llm=french_by_the_phone(device, languages),
                     device=device)
    assert languages
    assert set(languages) == {""}                             # "search" was walked in English
    assert ("language", OWN, "") in device.setting_log


def test_a_language_that_cannot_be_set_back_ends_the_walk(tmp_path: Path) -> None:
    ctx, device = context(tmp_path), phone()
    set_up(device)
    device.set_app_language = lambda package, tags: None      # type: ignore[method-assign]
    result = pipeline.explore(ctx, rewalk=True, llm=french_by_the_phone(device), device=device)
    assert "could not be put back" in result.stopped
    assert "fr" in result.stopped
    book = json.loads(ctx.space.book.read_text())
    assert {j["id"]: j["status"] for j in book["journeys"]}["search"] == "proposed"


def test_what_was_typed_is_forgotten_when_the_app_is_put_back(tmp_path: Path) -> None:
    device = phone()
    set_up(device)
    guard = Guard(OWN)
    guard.note_typed("buy milk")
    assert guard._typed_it("buy milk")
    restorer(device, "", OWN, "clear", guard)()
    assert not guard._typed_it("buy milk")
