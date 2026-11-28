"""Accessibility of an app's journeys: the checks fed from what walks saved, the walks made
under a condition, and the scorecard."""

import json
from pathlib import Path
from typing import Any

import pytest

from fakes import PNG, FakeClock, FakeLLM, FakePhone, FakeScreen, el
from journey import access, pipeline
from journey.book import write_json
from journey.catalog import Platform, find_app
from journey.cli import main
from journey.config import Settings
from journey.device.android import Adb, AndroidDevice
from journey.device.conditions import DARK, LARGE_TEXT, Condition, applied
from journey.errors import ConfigError, DeviceError
from journey.explore import Recorder, read_probe, read_steps, read_tree
from journey.llm import Request
from journey.screen import Observation, screen_from_dict, screen_to_dict
from journey.workspace import AppSpace, RunSpace, Workspace

HOME = Observation(png=PNG, foreground="com.example", size=(1080, 2400), elements=(
    el(0, "Search", bounds=(40, 200, 1040, 340), focusable=True),
    el(1, "", cls="android.widget.ImageButton", bounds=(900, 400, 1040, 540))))
RESULTS = Observation(png=PNG, foreground="com.example", size=(1080, 2400), elements=(
    el(0, "Moon", bounds=(40, 200, 1040, 340), focusable=True),))
BOOK = {"journeys": [{"id": "search", "name": "Search and read", "goal": "read an article",
                      "done_when": "the article is open"},
                     {"id": "menu", "name": "Open the menu", "goal": "see the menu"}]}


def app_with_run(tmp_path: Path, trees: bool = True) -> tuple[AppSpace, RunSpace]:
    """An app whose run walked two journeys: one taps Search then a result, one taps a
    button with no name."""
    space = AppSpace(tmp_path)
    run = space.run("run-1")
    recorder = Recorder(run)
    walked = [("search", HOME, "tap", 0, "Home"), ("search", RESULTS, "tap", 0, "Results"),
              ("menu", HOME, "tap", 1, "Home")]
    lines = []
    for seq, (journey, screen, kind, target, name) in enumerate(walked, 1):
        shot, _ = recorder.save_shot(seq, PNG)
        line = {"seq": seq, "journey_id": journey, "screen": name, "done": True, "shot": shot,
                "kind": kind, "target": target, "signature": name, "action": f"tap {name}"}
        if trees:
            line.update(tree=recorder.save_tree(seq, screen), settled=True)
        lines.append(line)
    run.steps.write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    return space, run


def model(picks: list[int] | None = None, seen: list[Request] | None = None) -> FakeLLM:
    answers = iter(picks or [])

    def answer(request: Request) -> dict[str, Any]:
        if seen is not None:
            seen.append(request)
        if "screen reader" in request.system and "You cannot see" in request.system:
            return {"pick": next(answers, 1), "sure": True, "trouble": ""}
        return {"findings": [], "summary": "nothing to report"}

    return FakeLLM(answer, cost_usd=0.01)


def test_a_saved_screen_comes_back_as_it_was(tmp_path: Path) -> None:
    run = RunSpace(tmp_path)
    recorder = Recorder(run)
    file = recorder.save_tree(7, HOME)
    back = read_tree(run, file)
    assert file == "shots/0007.json"
    assert back is not None
    assert back.elements == HOME.elements
    assert back.elements[0].focusable
    assert read_tree(run, "") is None
    assert screen_from_dict({**screen_to_dict(HOME), "from_a_newer_version": 1}).size == back.size
    probe = recorder.save_probe(7, {"motion": {"changes": 2}})
    assert read_probe(run, probe) == {"motion": {"changes": 2}}
    assert read_probe(run, "") == {}


def test_every_saved_screen_check_runs_for_each_journey_and_is_kept(tmp_path: Path) -> None:
    space, run = app_with_run(tmp_path)
    said: list[str] = []
    results = access.check_run(space, run, BOOK, model([1, 1]), say=said.append)
    search, menu = results["journeys"]["search"], results["journeys"]["menu"]
    assert set(access.SAVED) <= set(search)
    assert search["reader"]["verdict"] == "can be done"
    assert menu["reader"]["verdict"] == "blocked"           # the button it needs has no name
    assert search["keys"]["verdict"] == "can be done"
    assert menu["keys"]["verdict"] == "blocked"             # and it cannot take focus
    assert search["motion"]["verdict"] == "passes"
    assert search["words"]["verdict"] == "passes"
    assert len(search["colours"]["screens"]) == 2
    assert search["reader"]["run"] == "run-1"
    assert access.read_results(space)["journeys"] == results["journeys"]
    assert "Search and read: screen reader: can be done" in said
    assert "Open the menu: keyboard and switch: blocked" in said


def test_the_scorecard_is_rebuilt_with_every_result(tmp_path: Path) -> None:
    space, run = app_with_run(tmp_path)
    results = access.check_run(space, run, BOOK, model([1, 1]), only=("reader", "keys"))
    rows = {r["id"]: r for r in results["scorecard"]["rows"]}
    assert rows["4.1.2"]["status"] == "fails"               # the button with no name
    assert rows["2.1.1"]["status"] == "fails"               # that cannot take focus
    assert rows["2.5.8"]["status"] == "no problem found"    # targets were checked and are fine
    assert rows["1.4.3"]["status"] == "not checked"         # the colour check did not run
    assert results["scorecard"]["checks_run"] == ["keys", "reader"]


def test_the_listener_is_told_where_each_step_leads(tmp_path: Path) -> None:
    space, run = app_with_run(tmp_path)
    seen: list[Request] = []
    access.check_run(space, run, BOOK, model([1, 1], seen), journey_id="search",
                     only=("reader",))
    assert "You want to get to: Results" in seen[0].prompt              # the next screen
    assert "You want to get to: the article is open" in seen[1].prompt  # the journey's result


def test_checking_one_journey_or_one_check_keeps_everything_else(tmp_path: Path) -> None:
    space, run = app_with_run(tmp_path)
    access.check_run(space, run, BOOK, model([1, 1]), only=("reader",))
    write_json(space.access, {**access.read_results(space), "kept": True})
    again = access.check_run(space, run, BOOK, model(), journey_id="menu", only=("keys",))
    assert again["kept"] is True
    assert again["journeys"]["search"]["reader"]["verdict"] == "can be done"
    assert set(again["journeys"]["menu"]) >= {"reader", "keys"}
    with pytest.raises(ConfigError, match="did not walk"):
        access.check_run(space, run, BOOK, model(), journey_id="nope")


def test_a_run_from_before_screens_were_saved_says_what_to_do(tmp_path: Path) -> None:
    space, run = app_with_run(tmp_path, trees=False)
    search = access.check_run(space, run, BOOK, model())["journeys"]["search"]
    for check in ("reader", "keys", "words", "motion"):
        assert search[check]["verdict"] == "not checked", check
        assert "walk the app again" in search[check]["summary"]
    assert len(search["colours"]["screens"]) == 2            # the pictures can still be reviewed


def test_a_screen_still_changing_after_the_wait_is_a_hint_not_a_failure(tmp_path: Path) -> None:
    """A slow page does that too: without a watch it is a reason to look, no more."""
    space, run = app_with_run(tmp_path)
    steps = read_steps(run)
    steps[0]["settled"] = False
    run.steps.write_text("\n".join(json.dumps(s) for s in steps) + "\n")
    results = access.check_run(space, run, BOOK, model(), only=("motion",))
    found = results["journeys"]["search"]["motion"]
    assert found["verdict"] == "check"
    assert found["findings"][0]["screen"] == "Home"
    rows = {r["id"]: r["status"] for r in results["scorecard"]["rows"]}
    assert rows["2.2.2"] == "no problem found"               # no rule is failed on a hint


def test_one_screenshot_gets_every_check_its_data_allows() -> None:
    both = access.check_screen(model([1]), PNG, HOME, want="search", large_text=True)
    assert both["reader"]["find"]["picked"] == "Search, button"
    assert "unlabeled" in [f["kind"] for f in both["reader"]["findings"]]
    assert {"colours", "large_text", "words", "fit"} <= set(both)
    picture_only = access.check_screen(model(), PNG)
    assert "not run" in picture_only["reader"]["note"]
    assert "words" not in picture_only


# ---- the phone's settings ---------------------------------------------------------------------
WIKI = "org.wikipedia"


def phone() -> FakePhone:
    return FakePhone([
        FakeScreen("home", [el(0, "Search", focusable=True, package=WIKI),
                            el(1, "Settings", focusable=True, package=WIKI)],
                   showing=("MainActivity",), taps={"Search": "search"}, foreground=WIKI),
        FakeScreen("search", [el(0, "Moon", focusable=True, package=WIKI)],
                   showing=("SearchActivity",), foreground=WIKI),
    ], start="home", package=WIKI)


def test_a_condition_is_put_back_even_when_the_walk_fails() -> None:
    device = phone()
    device.settings["system", "font_scale"] = "1.15"
    during = []

    def broken_walk() -> None:
        with applied(device, LARGE_TEXT):
            during.append(device.get_setting("system", "font_scale"))
            raise RuntimeError("the walk broke")

    with pytest.raises(RuntimeError):
        broken_walk()
    assert during == ["2.0"]
    assert device.get_setting("system", "font_scale") == "1.15"
    with applied(device, DARK):
        assert device.night_mode() == "yes"
    assert device.night_mode() == "no"


# ---- walks made under a condition -------------------------------------------------------------
APP = find_app("wikipedia")


def workspace_with_a_walked_journey(tmp_path: Path) -> pipeline.Context:
    ctx = pipeline.Context(Settings(home=tmp_path, quiet_seconds=1), Workspace(tmp_path), APP,
                           Platform.ANDROID)
    ctx.space.root.mkdir(parents=True)
    write_json(ctx.space.book, {
        "app": APP.id, "platform": "android", "phase": "explore done", "phase_detail": "",
        "journeys": [
            {"id": "search", "name": "Search", "goal": "find an article", "steps": ["tap Search"],
             "importance": 0.9, "origin": "research", "status": "completed",
             "shots": [{"seq": 1, "file": "shots/0001.png", "screen": "Home", "action": "tap"}],
             "run_id": "run-1", "outcome": "the search screen is open"},
            {"id": "donate", "name": "Donate", "goal": "give money", "steps": ["tap Donate"],
             "importance": 0.5, "origin": "research", "status": "blocked"}]})
    return ctx


def walker(seen: list[Request]) -> FakeLLM:
    clock = FakeClock()
    turns = iter([{"type": "tap", "element": 0}, None])

    def answer(request: Request) -> dict[str, Any]:
        seen.append(request)
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "the search screen is showing"}
        if "review" in request.system:
            return {"findings": [], "summary": "fine"}
        base = {"type": "wait", "element": -1, "x": -1, "y": -1, "text": "", "submit": False,
                "direction": ""}
        ready = "Getting ready" in request.prompt        # the app is already on its start
        action = None if ready else next(turns, None)
        return {"screen": "Home" if action else "Search", "thinking": "by ear",
                "journey_state": "working" if action else "completed", "note": "",
                "last_result": "first", "last_result_note": "", "ops": [],
                "stopped_by": "", "action": {**base, **(action or {})}}

    return FakeLLM(answer, clock, seconds=1, cost_usd=0.01)


def test_a_walk_by_ear_gets_no_picture_and_leaves_the_real_list_alone(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    before = ctx.space.book.read_text()
    seen: list[Request] = []
    results = pipeline.live_walk(ctx, "blind", llm=walker(seen), device=phone())
    moves = [r for r in seen if "You are blind" in r.system or "you are blind" in r.system]
    assert moves
    assert all(r.images == () for r in moves)                # never a picture
    assert "[0] Search, button" in moves[0].prompt           # only what is read out
    assert "Donate" not in moves[0].prefix                   # only completed journeys are walked
    blind = results["journeys"]["search"]["blind"]
    assert (blind["verdict"], blind["moves"]) == ("can be done", 2)
    assert ctx.space.book.read_text() == before              # the real list was not touched
    assert not ctx.space.runs.exists()                       # nor the real runs
    assert ctx.space.condition("blind").runs.is_dir()


def test_a_walk_under_a_setting_sets_it_and_puts_it_back(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    results = pipeline.live_walk(ctx, "large-text", llm=walker([]), device=device)
    assert ("system", "font_scale", "2.0") in device.setting_log
    assert device.get_setting("system", "font_scale") == ""          # as it was: not set
    large = results["journeys"]["search"]["large_text"]
    assert large["walk"] == "can be done"
    assert large["verdict"] == "passes"                      # the fake model reports nothing
    assert [s["screen"] for s in large["screens"]] == ["Home"]


def test_the_motion_walk_watches_each_new_kind_of_screen(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    (ctx.space.root / "stop").write_text("")                 # a stale stop request is cleared
    results = pipeline.live_walk(ctx, "motion", llm=walker([]), device=phone())
    motion = results["journeys"]["search"]["motion"]
    assert motion["verdict"] == "passes"
    assert "screens were watched" in motion["summary"]
    run = ctx.space.condition("motion").latest_run()
    assert run is not None
    assert "motion" in read_probe(run, read_steps(run)[0]["probe"])


def test_an_unknown_walk_or_journey_is_refused(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    with pytest.raises(ConfigError, match="unknown walk"):
        pipeline.live_walk(ctx, "sideways", llm=walker([]), device=phone())
    with pytest.raises(ConfigError, match="unknown journeys: nope"):
        pipeline.live_walk(ctx, "blind", ("nope",), llm=walker([]), device=phone())


# ---- the commands -------------------------------------------------------------------------------
def test_the_screen_command_needs_a_real_file(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    assert main(["screen", str(tmp_path / "missing.png")]) == 2
    (tmp_path / "shot.png").write_bytes(PNG)
    (tmp_path / "bad.json").write_text("not json")
    assert main(["screen", str(tmp_path / "shot.png"), "--tree", str(tmp_path / "bad.json")]) == 2


def test_the_scorecard_command_prints_the_table(tmp_path: Path, monkeypatch: Any,
                                                capsys: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    assert main(["scorecard", "wikipedia"]) == 2             # nothing checked yet: says so
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    sub, run = app_with_run(space.root)
    access.check_run(sub, run, BOOK, model([1, 1]), only=("reader",))
    assert main(["scorecard", "wikipedia", "--save", str(tmp_path / "card.md")]) == 0
    text = (tmp_path / "card.md").read_text()
    assert text.startswith("# Accessibility scorecard: Wikipedia")
    assert "| 4.1.2 Name, Role, Value | A |" in text
    capsys.readouterr()
    assert main(["scorecard", "wikipedia", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["fails"] >= 1


def test_a_walk_under_a_condition_adds_nothing_to_the_list(tmp_path: Path) -> None:
    """The agent may want to add a journey it notices; these walks are of the ones given."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    clock = FakeClock()

    def answer(request: Request) -> dict[str, Any]:
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "seen"}
        base = {"type": "wait", "element": -1, "x": -1, "y": -1, "text": "", "submit": False,
                "direction": ""}
        add = {"op": "add", "id": "", "name": "Something else", "goal": "g", "steps": ["s"],
               "needs_first": "", "done_when": "", "importance": 0.5, "needs_account": False,
               "reason": "noticed it", "sources": []}
        return {"screen": "Home", "thinking": "t", "journey_state": "completed", "note": "",
                "last_result": "first", "last_result_note": "", "journey_ops": [add],
                "journey_note": "", "stopped_by": "", "action": base}

    results = pipeline.live_walk(ctx, "blind", llm=FakeLLM(answer, clock, seconds=1),
                                 device=phone())
    assert list(results["journeys"]) == ["search"]


def test_a_run_with_no_journey_steps_still_gives_a_scorecard(tmp_path: Path, monkeypatch: Any,
                                                             capsys: Any) -> None:
    """A walk stopped while getting the app ready: nothing to check, and no crash."""
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    run = space.run("run-1")
    Recorder(run)
    run.steps.write_text(json.dumps({"seq": 1, "journey_id": "", "screen": "Splash"}) + "\n")
    write_json(space.book, {"app": APP.id, "platform": "android", "journeys": []})
    results = access.check_run(space, run, {"journeys": []}, model())
    assert results["journeys"] == {}
    assert results["scorecard"]["counts"]["not checked"] == len(results["scorecard"]["rows"])


def test_a_walk_that_was_stopped_is_not_checked_not_failed(tmp_path: Path) -> None:
    """Stopped by a person, or out of moves: that says nothing about the app."""
    space, run = app_with_run(tmp_path)
    for stopped in ("interrupted", "out_of_moves"):
        walked = {"journeys": [{"id": "search", "name": "Search and read", "status": "partial",
                                "stopped_by": stopped, "outcome": "interrupted: stopped"}]}
        for check in ("blind", "large_text", "dark"):
            found = access.record_live(space, check, run, walked, model())
            entry = found["journeys"]["search"][check]
            assert entry["verdict"] == "not checked", (stopped, check)
        rows = {r["id"]: r["status"] for r in found["scorecard"]["rows"]}
        assert rows["4.1.2"] == "not checked"                # no rule fails, none is "clear"
        assert rows["1.4.4"] == "not checked"
    never = {"journeys": [{"id": "search", "name": "Search and read", "status": "proposed"}]}
    assert access.record_live(space, "blind", run, never, model()
                              )["journeys"]["search"]["blind"]["verdict"] == "not checked"
    blocked = {"journeys": [{"id": "search", "name": "Search and read", "status": "blocked",
                             "stopped_by": "other", "outcome": "nothing is named Search"}]}
    stuck = access.record_live(space, "blind", run, blocked, model())
    assert stuck["journeys"]["search"]["blind"]["verdict"] == "blocked"   # the app did that
    assert {r["id"]: r["status"] for r in stuck["scorecard"]["rows"]}["4.1.2"] == "fails"


def test_dark_mode_is_not_changed_when_it_cannot_be_read() -> None:
    device = phone()
    device.night = ""                                        # the phone gave no answer
    with pytest.raises(DeviceError, match="could not read"), applied(device, DARK):
        pass
    assert device.setting_log == []                          # nothing was touched


def test_every_setting_is_put_back_even_if_one_of_them_fails() -> None:
    device = phone()
    both = Condition("both", "both", settings=(("system", "font_scale", "2.0"),
                                               ("secure", "high_text_contrast_enabled", "1")))
    real_put = device.put_setting

    def flaky(namespace: str, key: str, value: str) -> None:
        if key == "font_scale" and value == "":
            raise DeviceError("adb went away")
        real_put(namespace, key, value)

    device.put_setting = flaky                               # type: ignore[method-assign]

    def walk() -> None:
        with applied(device, both):
            pass

    with pytest.raises(DeviceError, match="set by hand"):
        walk()
    assert device.get_setting("secure", "high_text_contrast_enabled") == ""   # put back anyway


def test_a_colour_review_keeps_the_picture_it_was_made_from(tmp_path: Path) -> None:
    """Two journeys showing the same kind of screen share one review, and the finding stays
    with the screenshot it was made from."""
    space, run = app_with_run(tmp_path)
    seen: list[Request] = []
    results = access.check_run(space, run, BOOK, model(seen=seen), only=("colours",))
    home_for_search = results["journeys"]["search"]["colours"]["screens"][0]
    home_for_menu = results["journeys"]["menu"]["colours"]["screens"][0]
    assert home_for_menu == home_for_search                  # the same review, the same shot
    assert home_for_menu["shot"] == "shots/0001.png"
    assert len(seen) == 2                                    # Home once, Results once


def test_two_accessibility_checks_cannot_run_at_once_for_one_app(tmp_path: Path) -> None:
    space, run = app_with_run(tmp_path)

    def second(request: Request) -> dict[str, Any]:
        with pytest.raises(ConfigError, match="another accessibility check"):
            access.check_run(space, run, BOOK, model(), only=("motion",))
        return {"findings": [], "summary": "fine"}

    access.check_run(space, run, BOOK, FakeLLM(second), journey_id="search", only=("words",))


def test_a_phone_named_by_serial_must_be_an_emulator() -> None:
    with pytest.raises(ConfigError, match="not an emulator"):
        AndroidDevice(adb=Adb(exe="adb"), serial="R58M12345")
