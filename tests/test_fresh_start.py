"""Every journey of a walk starts from the emulator snapshot, so what one journey switched
in the app (its language, region, theme, sort order) does not carry into the next. Without
a snapshot the app is only reopened, and the run says so."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fakes import FakeLLM, FakePhone, FakeScreen, el
from journey import cli, modules, pipeline
from journey.book import write_json
from journey.catalog import Platform, find_app
from journey.config import Settings
from journey.errors import NotRestoredError
from journey.explore import read_steps
from journey.explore.agent import NO_SNAPSHOT
from journey.llm import Request
from journey.workspace import Workspace
from test_explorer import tap, turn

APP = find_app("wikipedia")
BG = el(9, "", cls="android.widget.FrameLayout", clickable=False, bounds=(0, 0, 1080, 2400),
        package=APP.android_package)
WALKING = "== The journey you are walking ==\n"


def phone() -> FakePhone:
    """An app whose language can be switched, and kept: a restart does not undo it."""
    own = APP.android_package
    device = FakePhone([
        FakeScreen("home", [BG, el(0, "Language", package=own), el(1, "Search", package=own)],
                   taps={"Language": "language", "Search": "search"}, foreground=own),
        FakeScreen("language", [BG, el(0, "Français", package=own)],
                   sets={"Français": ("language", "fr")}, foreground=own),
        FakeScreen("search", [BG, el(0, "Query", package=own)], foreground=own),
    ], start="home", package=own)
    device.reader = SimpleNamespace(name="fake reader")      # type: ignore[attr-defined]
    return device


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


def model(device: FakePhone, starts: dict[str, dict[str, str]]) -> FakeLLM:
    """Walks "french" by switching the app to French, and notes the app's own settings as
    each journey begins."""

    def answer(request: Request) -> dict[str, Any]:
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "shown"}
        if "review" in request.system:
            return {"findings": [], "summary": "fine"}
        if WALKING not in request.prompt:
            return turn(state="completed", screen="Home")    # getting ready, looks, lessons
        focus = request.prompt.split(WALKING)[1].split("]")[0].lstrip("[")
        starts.setdefault(focus, dict(device.prefs))
        if focus == "french" and device.prefs.get("language") != "fr":
            return turn(tap(1), screen=device.current)        # Language, then Français
        return turn(state="completed", screen=device.current)

    return FakeLLM(answer)


def test_a_setting_one_journey_switches_does_not_reach_the_next_one(tmp_path: Path) -> None:
    ctx, device, starts = context(tmp_path), phone(), {}
    device.save_snapshot("clean")                             # the app in English
    pipeline.explore(ctx, rewalk=True, llm=model(device, starts), device=device,
                     snapshot="clean")
    assert device.prefs == {}                                 # the last load put it back
    assert starts == {"french": {}, "search": {}}             # not French for "search"
    run = ctx.space.latest_run()
    assert run is not None
    steps = read_steps(run)
    firsts = {s["journey_id"]: s for s in reversed(steps) if s["journey_id"]}
    assert all(s["fresh_start"] and s["reopened"] for s in firsts.values())
    extra = json.loads(run.meta.read_text())["extra"]
    assert extra["restores"]["count"] >= 1                    # before "search" at least
    assert "not_fresh" not in extra


def test_without_a_snapshot_the_run_says_its_starts_were_not_fresh(tmp_path: Path) -> None:
    ctx, device, starts = context(tmp_path), phone(), {}
    pipeline.explore(ctx, rewalk=True, llm=model(device, starts), device=device)
    assert starts["search"] == {"language": "fr"}             # it carried: nothing to load
    assert not any(what.startswith("load") for what in device.inputs)
    run = ctx.space.latest_run()
    assert run is not None
    steps = read_steps(run)
    assert not any(s["fresh_start"] for s in steps)           # reopened, never fresh
    assert any(s["reopened"] for s in steps)
    extra = json.loads(run.meta.read_text())["extra"]
    assert extra["not_fresh"] == NO_SNAPSHOT
    assert "restores" not in extra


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


def test_the_second_pass_and_a_walk_by_ear_start_each_journey_from_the_snapshot(
        tmp_path: Path) -> None:
    ctx, device = context(tmp_path, status="completed"), phone()
    device.save_snapshot("clean")
    warned: list[str] = []
    pipeline.build(ctx, modules.picks("colours:dark"), llm=model(device, {}), device=device,
                   snapshot="clean", warn=warned.append)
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
                              device=device, snapshot="clean")
    assert device.inputs.count("load clean") - before == 2
    run = ctx.space.walk("by-ear").latest_run()
    assert run is not None
    assert {s["journey_id"] for s in read_steps(run) if s["fresh_start"]} >= {"search"}


def test_reopening_the_app_inside_a_journey_is_not_a_fresh_start(tmp_path: Path) -> None:
    """Only a start from the snapshot is fresh: the app reopened halfway (the agent's own
    restart) still has what the journey switched."""
    ctx, device = context(tmp_path), phone()
    device.save_snapshot("clean")
    asked: list[str] = []

    def answer(request: Request) -> dict[str, Any]:
        if WALKING not in request.prompt:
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


def test_a_phone_that_cannot_be_put_back_walks_nothing_more(tmp_path: Path) -> None:
    ctx, device = context(tmp_path), phone()
    device.save_snapshot("clean")
    loads = 0
    load = device.load_snapshot

    def flaky(name: str) -> None:
        nonlocal loads
        loads += 1
        if loads > 2:                                         # the start, after the look
            raise NotRestoredError("the emulator did not come back")
        load(name)

    device.load_snapshot = flaky                              # type: ignore[method-assign]
    result = pipeline.explore(ctx, rewalk=True, llm=model(device, {}), device=device,
                              snapshot="clean")
    assert result.stopped.startswith("failed: the phone could not be put back to the snapshot")
    book = json.loads(ctx.space.book.read_text())
    assert {j["id"]: j["status"] for j in book["journeys"]}["search"] == "proposed"
