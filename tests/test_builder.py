"""The builder: picked modules fed from what walks saved, the walks made for them, the
results file and the commands around it."""

import json
import os
import shutil
import threading
import time
import urllib.request
from dataclasses import replace
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from a11y_lens import modules
from a11y_lens.module import LIGHT, Module, Result, Tools, Walked, cut_short, stuck
from journey_core.book import read_book, write_json
from journey_core.errors import ConfigError, DeviceError, LLMError, NotRestoredError
from journey_core.llm import Request
from journey_core.screen import Observation, screen_from_dict, screen_to_dict
from journey_core.testing import DARK_PNG, PNG, FakeClock, FakeLLM, FakePhone, FakeScreen, el
from journey_core.workspace import CAPTURE_WALK, AppSpace, RunSpace, Workspace
from journey_walker.device.android import Adb, AndroidDevice
from journey_walker.device.android.settings import AndroidChanges as Condition
from journey_walker.device.android.settings import applied
from journey_walker.device.conditions import DARK, LARGE_TEXT, language
from journey_walker.explore import Recorder, read_probe, read_steps, read_tree

from journey import builder, pipeline
from journey.builder.plan import current, out_of_date
from journey.catalog import Platform, find_app
from journey.cli import main
from journey.config import Settings
from journey.live import app_state
from journey.live.server import make_handler

HOME = Observation(png=PNG, foreground="com.example", size=(1080, 2400), elements=(
    el(0, "Search", bounds=(40, 200, 1040, 340), focusable=True),
    el(1, "", cls="android.widget.ImageButton", bounds=(900, 400, 1040, 540))))
RESULTS = Observation(png=PNG, foreground="com.example", size=(1080, 2400), elements=(
    el(0, "Moon", bounds=(40, 200, 1040, 340), focusable=True),))
BOOK = {"journeys": [{"id": "search", "name": "Search and read", "goal": "read an article",
                      "done_when": "the article is open", "status": "completed",
                      "run_id": "run-1"},
                     {"id": "menu", "name": "Open the menu", "goal": "see the menu",
                      "status": "completed", "run_id": "run-1"}]}
RULES = modules.rules()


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


def run_modules(space: AppSpace, names: str, llm: FakeLLM | None = None,
                journey_ids: tuple[str, ...] = (), **more: Any) -> dict[str, Any]:
    return builder.build(space, BOOK, modules.picks(names), RULES, Tools(llm or model([1, 1])),
                         journey_ids, **more)


def of(results: dict[str, Any], journey: str, pick: str) -> dict[str, Any]:
    found: dict[str, Any] = results["journeys"][journey]["results"][pick]
    return found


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


# ---- picked modules, fed from a saved walk ------------------------------------------------------
def test_only_the_picked_modules_run_for_each_journey_and_are_kept(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    said: list[str] = []
    results = run_modules(space, "reader,keys,words,colours", say=said.append)
    assert set(results["journeys"]["search"]["results"]) == {
        "reader", "keys", "words", "colours"}                       # and nothing else
    # it can be done by ear, but the screen has a button with no name on the way: that
    # fails the screen, as it does on one screenshot
    assert of(results, "search", "reader")["verdict"] == "fails"
    assert of(results, "menu", "reader")["verdict"] == "fails"      # the button it needs
    assert of(results, "search", "keys")["verdict"] == "no problem found"
    assert of(results, "menu", "keys")["verdict"] == "fails"        # and cannot take focus
    assert of(results, "search", "words")["verdict"] == "no problem found"
    assert of(results, "search", "colours")["facts"]["screens"] == 2
    reader = of(results, "search", "reader")
    assert (reader["module"], reader["walk"], reader["run"]) == ("reader", "light", "run-1")
    assert builder.read_results(space)["journeys"] == results["journeys"]
    assert "Search and read: Screen reader, replayed: fails" in said
    assert "Open the menu: Keyboard: fails" in said


def test_the_scorecard_is_rebuilt_with_every_result(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    results = run_modules(space, "reader,keys")
    rows = {r["id"]: r for r in results["scorecard"]["rows"]}
    assert rows["4.1.2"]["status"] == "fails"               # the button with no name
    assert rows["2.1.1"]["status"] == "fails"               # that cannot take focus
    assert rows["2.5.8"]["status"] == "no problem found"    # targets were checked and are fine
    assert rows["1.4.3"]["status"] == "not checked"         # the colour module did not run
    assert results["scorecard"]["checks_run"] == ["keys", "reader"]


def test_the_listener_is_told_where_each_step_leads(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    seen: list[Request] = []
    run_modules(space, "reader", model([1, 1], seen), ("search",))
    assert "You want to get to: Results" in seen[0].prompt              # the next screen
    assert "You want to get to: the article is open" in seen[1].prompt  # the journey's result


def test_running_one_module_on_one_journey_keeps_everything_else(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    run_modules(space, "reader")
    write_json(space.results, {**builder.read_results(space), "kept": True})
    again = run_modules(space, "keys", model(), ("menu",))
    assert again["kept"] is True
    assert of(again, "search", "reader")["verdict"] == "fails"
    assert set(again["journeys"]["menu"]["results"]) == {"reader", "keys"}
    assert "keys" not in again["journeys"]["search"]["results"]
    with pytest.raises(ConfigError, match=r"\bnope\b"):
        run_modules(space, "keys", model(), ("nope",))


# ---- what is judged again --------------------------------------------------------------------
def test_an_unchanged_result_is_kept_and_not_judged_again(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    first = run_modules(space, "words", journey_ids=("search",))
    filed = of(first, "search", "words")
    assert (filed["run"], filed["light_run"], filed["version"]) == ("run-1", "", "words-2")
    llm, said = model(), []
    again = run_modules(space, "words", llm, ("search",), say=said.append)
    assert llm.requests == []                                # the model is not called
    assert of(again, "search", "words") == filed             # the result is kept as it was
    assert said == ["modules: 0 judged, 1 kept as current (nothing they were judged on "
                    "changed; --rejudge judges them again)"]


def test_a_result_from_before_versions_were_recorded_is_kept(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    run_modules(space, "words", journey_ids=("search",))
    results = builder.read_results(space)
    for key in ("version", "light_run"):
        del results["journeys"]["search"]["results"]["words"][key]
    write_json(space.results, results)
    llm = model()
    run_modules(space, "words", llm, ("search",))
    assert llm.requests == []


def test_a_new_walk_of_the_journey_is_judged_again(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    run_modules(space, "words", journey_ids=("search",))
    scratch_walk(space, "light", "run-2", {"search": {"status": "completed"}}, ("search",))
    llm = model()
    again = run_modules(space, "words", llm, ("search",))
    assert llm.requests                                      # judged on the new walk
    assert of(again, "search", "words")["run"] == "run-2"


def test_a_new_light_walk_judges_again_what_was_compared_with_it(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    second_pass(space, "run-2", {"search": {"status": "completed"}}, ("search",))
    first = of(run_modules(space, "colours:dark", journey_ids=("search",)),
               "search", "colours:dark")
    assert (first["run"], first["light_run"]) == ("run-2", "run-1")
    results = builder.read_results(space)                    # as if judged against another
    results["journeys"]["search"]["results"]["colours:dark"]["light_run"] = "run-0"
    write_json(space.results, results)
    llm = model()
    run_modules(space, "colours:dark", llm, ("search",))
    assert llm.requests


def test_a_module_whose_version_was_bumped_judges_again(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    calls: list[str] = []

    def judge(tools: Tools, walked: Walked) -> Result:
        calls.append(walked.id)
        return Result("no problem found", "fine")

    def mine(version: str) -> list[modules.Pick]:
        return [modules.Pick(Module("mine", "Mine", "a test", "nobody", judge=judge,
                                    version=version), LIGHT)]

    builder.build(space, BOOK, mine("1"), RULES, Tools(None), ("search",))
    builder.build(space, BOOK, mine("1"), RULES, Tools(None), ("search",))
    assert calls == ["search"]                               # the second build kept it
    again = builder.build(space, BOOK, mine("2"), RULES, Tools(None), ("search",))
    assert calls == ["search", "search"]
    assert of(again, "search", "mine")["version"] == "2"


def test_a_result_that_was_not_checked_is_tried_again(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    calls: list[str] = []

    def judge(tools: Tools, walked: Walked) -> Result:
        calls.append(walked.id)
        return Result("not checked", "the model could not be reached")

    picked = [modules.Pick(Module("mine", "Mine", "a test", "nobody", judge=judge), LIGHT)]
    builder.build(space, BOOK, picked, RULES, Tools(None), ("search",))
    builder.build(space, BOOK, picked, RULES, Tools(None), ("search",))
    assert calls == ["search", "search"]


def test_rejudge_judges_every_result_again(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    run_modules(space, "words,keys")
    llm, said = model(), []
    run_modules(space, "words,keys", llm, rejudge=True, say=said.append)
    assert llm.requests                                      # words asks the model again
    assert said[-1] == "modules: 4 judged, 0 kept as current"


def test_rewalking_judges_again_what_it_walked(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    second_pass(space, "run-2", {"search": {"status": "completed"}}, ("search",))
    run_modules(space, "colours:dark", journey_ids=("search",))

    def walker(walk: str, ids: Any, plain: Any) -> dict[str, str]:
        if walk == "dark":
            second_pass(space, "run-3", {"search": {"status": "completed"}}, ("search",))
        return {}

    llm = model()
    again = run_modules(space, "colours:dark", llm, ("search",), walker=walker, rewalk=True)
    assert llm.requests
    assert of(again, "search", "colours:dark")["run"] == "run-3"


def test_a_build_says_on_the_dashboard_how_many_it_judged_and_kept(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    run_modules(space, "keys", journey_ids=("search",))
    told: list[tuple[int, int, str, str]] = []

    class Told:
        def plan(self, walks: Any, journeys: int) -> None:
            pass

        def judging(self, done: int, total: int, journey: str, tally: str = "") -> None:
            told.append((done, total, journey, tally))

    run_modules(space, "keys,words", journey_ids=("search",), watch=Told())
    assert told == [(0, 1, "Search and read", ""), (1, 1, "", "1 judged, 1 kept as current")]


def test_a_run_from_before_screens_were_saved_says_what_to_do(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path, trees=False)
    results = run_modules(space, "reader,keys,words,colours", model())
    for pick in ("reader", "keys", "words"):
        found = of(results, "search", pick)
        assert found["verdict"] == "not checked", pick
        assert "walk the journey again" in found["summary"]
    assert of(results, "search", "colours")["facts"]["screens"] == 2   # pictures still work


def test_motion_is_judged_from_its_own_watched_walk_only(tmp_path: Path) -> None:
    """A light walk's "still changing when the wait ran out" is no evidence: a slow page
    does that too. Without its own walk the motion module says nothing."""
    space, run = app_with_run(tmp_path)
    steps = read_steps(run)
    steps[0]["settled"] = False
    run.steps.write_text("\n".join(json.dumps(s) for s in steps) + "\n")
    found = of(run_modules(space, "motion", model()), "search", "motion")
    assert found["verdict"] == "not checked"
    assert found["findings"] == []
    with pytest.raises(ConfigError, match="cannot judge a 'light' walk"):
        modules.picks("motion:light")
    with pytest.raises(ConfigError, match="cannot judge a 'high-contrast' walk"):
        modules.picks("colours:high-contrast")


def test_a_kind_of_screen_is_reviewed_once_however_many_journeys_show_it(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    seen: list[Request] = []
    results = run_modules(space, "colours", model(seen=seen))
    assert len(seen) == 2                                    # Home once, Results once
    assert of(results, "menu", "colours")["facts"]["screens"] == 1
    assert of(results, "menu", "colours")["cost_usd"] == 0   # the review was already paid for


def test_a_module_whose_walk_is_missing_says_so_and_nothing_is_walked(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    results = run_modules(space, "by-ear,colours:dark,localization:fr", model())
    for pick in ("by-ear", "colours:dark", "localization:fr"):
        found = of(results, "search", pick)
        assert found["verdict"] == "not checked", pick
        assert "none is saved" in found["summary"]
    rows = {r["id"]: r["status"] for r in results["scorecard"]["rows"]}
    assert rows["1.4.3"] == "not checked"                    # "not checked" clears no rule


def test_the_builder_runs_any_module_it_is_handed(tmp_path: Path) -> None:
    """It knows no module: one written here, with a walk of its own, runs like the rest."""
    space, _ = app_with_run(tmp_path)
    given: list[Walked] = []

    def judge(tools: Tools, walked: Walked) -> Result:
        given.append(walked)
        return Result("no problem found", f"{len(walked.steps)} steps on the {walked.walk} walk")

    mine = modules.Pick(Module("mine", "Mine", "a test", "nobody", judge=judge,
                               reference=True, walk="upside-down", walks=("upside-down",)),
                        "upside-down")
    asked: list[tuple[str, list[str]]] = []
    handed: list[list[str]] = []

    def walker(walk: str, ids: Any, plain: Any) -> dict[str, str]:
        asked.append((walk, list(ids)))
        handed.append(sorted(plain))
        if walk == "upside-down":                            # "make" it: copy the plain run
            scratch = space.walk(walk)
            run = scratch.run("run-9")
            run.root.mkdir(parents=True, exist_ok=True)
            source = space.run("run-1")
            (run.root / "shots").mkdir(exist_ok=True)
            for file in (source.root / "shots").iterdir():
                (run.root / "shots" / file.name).write_bytes(file.read_bytes())
            run.steps.write_text(source.steps.read_text())
            builder.save_walk(run, {"journeys": [{"id": "search", "status": "completed"},
                                                 {"id": "menu", "status": "blocked"}]})
        return {}

    results = builder.build(space, BOOK, [mine], RULES, Tools(None), walker=walker)
    assert asked == [("upside-down", ["search", "menu"])]    # the light walk was already saved
    assert handed == [["menu", "search"]]                    # and is handed to the walker
    assert of(results, "search", "mine")["summary"] == "2 steps on the upside-down walk"
    assert of(results, "search", "mine")["run"] == "run-9"
    search = next(w for w in given if w.id == "search")
    assert (search.ended, search.reference is not None) == ("completed", True)
    assert search.reference is not None
    assert search.reference.walk == LIGHT
    assert next(w for w in given if w.id == "menu").ended == "blocked"
    asked.clear()
    builder.build(space, BOOK, [mine], RULES, Tools(None), walker=walker)
    assert asked == []                                       # a saved walk is used again
    builder.build(space, BOOK, [mine], RULES, Tools(None), walker=walker, rewalk=True)
    assert [walk for walk, _ in asked] == ["light", "upside-down"]   # unless asked to rewalk


def test_two_builds_cannot_run_at_once_for_one_app(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)

    def second(request: Request) -> dict[str, Any]:
        with pytest.raises(ConfigError, match="another build"):
            run_modules(space, "keys", model())
        return {"findings": [], "summary": "fine"}

    run_modules(space, "words", FakeLLM(second), ("search",))


def test_a_build_of_one_journey_does_not_speak_for_the_whole_app(tmp_path: Path) -> None:
    """`journey build APP --journey search`: the other walked journey was not judged, so
    no rule reads "no problem found" on its account, and the row says how far it got."""
    space, _ = app_with_run(tmp_path)
    one = run_modules(space, "keys", journey_ids=("search",))
    assert of(one, "search", "keys")["verdict"] == "no problem found"
    rows = {r["id"]: r for r in one["scorecard"]["rows"]}
    assert (rows["2.5.1"]["status"], rows["2.5.1"]["why"]) == (
        "not checked", "keys: 1 of 2 journeys")
    assert one["scorecard"]["checks_run"] == ["keys"]       # it ran: it is listed
    assert one["scorecard"]["partly"] == {"keys": "1 of 2 journeys"}
    both = run_modules(space, "keys")
    rows = {r["id"]: r for r in both["scorecard"]["rows"]}
    assert (rows["2.5.1"]["status"], rows["2.5.1"]["why"]) == ("no problem found", "")
    assert both["scorecard"]["partly"] == {}
    # the views work the card out again, by the list as it stands now: the same rule
    shown = builder.read_results(space)
    builder.mark_judged_on(space, shown, BOOK, rules=RULES)
    assert {r["id"]: r["status"] for r in shown["scorecard"]["rows"]}["2.5.1"] \
        == "no problem found"
    more = {"journeys": [*BOOK["journeys"], {"id": "new", "name": "New", "goal": "g",
                                             "status": "completed", "run_id": "run-2"}]}
    builder.mark_judged_on(space, shown, more, rules=RULES)  # a journey walked since
    held = {r["id"]: r for r in shown["scorecard"]["rows"]}["2.5.1"]
    assert (held["status"], held["why"]) == ("not checked", "keys: 2 of 3 journeys")


def test_results_saved_with_the_old_word_are_shown_in_todays(tmp_path: Path) -> None:
    """A results file from before 0.2.2 says "passes". The dashboard gets its results
    through `mark_judged_on`, which reads them as a build does: "no problem found"."""
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    app_with_run(space.root)
    write_json(space.book, {"app": APP.id, "platform": "android", **BOOK})
    run_modules(space, "keys", journey_ids=("search",))
    saved = json.loads(space.results.read_text(encoding="utf-8"))
    saved["journeys"]["search"]["results"]["keys"]["verdict"] = "passes"
    space.results.write_text(json.dumps(saved), encoding="utf-8")
    assert builder.read_results(space)["journeys"]["search"]["results"]["keys"]["verdict"] \
        == "no problem found"
    shown = app_state(Workspace(tmp_path), APP, Platform.ANDROID,
                      judged_on=builder.mark_judged_on)["results"]
    assert shown["journeys"]["search"]["results"]["keys"]["verdict"] == "no problem found"
    assert "passes" not in json.dumps(shown)
    assert "passes" in space.results.read_text(encoding="utf-8")   # the file is not touched


def test_a_run_with_no_journey_to_judge_is_refused_plainly(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    with pytest.raises(ConfigError, match="no journey to judge"):
        builder.build(space, {"journeys": []}, modules.picks("keys"), RULES, Tools(None))
    assert builder.read_results(space) == {}
    empty = builder.scorecard({}, RULES)
    assert empty.counts["not checked"] == len(empty.rows)


# ---- the phone's settings ---------------------------------------------------------------------
WIKI = "org.wikipedia"


def phone() -> FakePhone:
    return FakePhone([
        FakeScreen("home", [el(0, "Search", focusable=True, package=WIKI,
                               resource_id=f"{WIKI}:id/search"),
                            el(1, "Settings", focusable=True, package=WIKI,
                               resource_id=f"{WIKI}:id/settings")],
                   showing=("MainActivity",), taps={"Search": "search"}, foreground=WIKI),
        FakeScreen("search", [el(0, "Moon", focusable=True, package=WIKI,
                                 resource_id=f"{WIKI}:id/result")],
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


def test_only_the_app_is_set_to_a_language_and_it_is_put_back() -> None:
    device = phone()
    device.language = "en-GB"

    def broken_walk() -> None:
        with applied(device, language("fr", WIKI)):
            assert device.app_language(WIKI) == "fr"
            raise RuntimeError("the walk broke")

    with pytest.raises(RuntimeError):
        broken_walk()
    assert device.app_language(WIKI) == "en-GB"
    assert device.setting_log == [("language", WIKI, "fr"), ("language", WIKI, "en-GB")]
    with pytest.raises(DeviceError, match="not a language tag"):
        language("fr; rm -rf", WIKI)
    device.language = None                                   # an old phone cannot say
    with pytest.raises(DeviceError, match="Android 13"), applied(device, language("ar", WIKI)):
        pass
    assert len(device.setting_log) == 2                      # nothing more was touched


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


def test_a_phone_named_by_serial_must_be_an_emulator() -> None:
    with pytest.raises(ConfigError, match="not an emulator"):
        AndroidDevice(adb=Adb(exe="adb"), serial="R58M12345")


# ---- walks made for modules ---------------------------------------------------------------------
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


def walker(seen: list[Request], element: int = 0) -> FakeLLM:
    """A model that taps one element in each journey walk, then says it is done; it also
    confirms second looks and reports nothing in reviews."""
    clock = FakeClock()
    tapped: set[str] = set()

    def answer(request: Request) -> dict[str, Any]:
        seen.append(request)
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "the search screen is showing"}
        if "review" in request.system:
            return {"findings": [], "summary": "fine"}
        if "screen reader" in request.system and "You cannot see" in request.system:
            return {"pick": 1, "sure": True, "trouble": ""}
        base = {"type": "wait", "element": -1, "x": -1, "y": -1, "text": "", "submit": False,
                "direction": ""}
        ready = "Getting ready" in request.prompt        # the app is already on its start
        walk = "blind" if "you are blind" in request.system.lower() else "sighted"
        action = None
        if not ready and "refused by the guard" not in request.prompt and walk not in tapped:
            tapped.add(walk)
            action = {"type": "tap", "element": element}
        return {"screen": "Home" if action else "Search", "thinking": "t",
                "journey_state": "working" if action else "completed", "note": "",
                "last_result": "first", "last_result_note": "", "ops": [],
                "stopped_by": "", "action": {**base, **(action or {})}}

    return FakeLLM(answer, clock, seconds=1, cost_usd=0.01)


def test_a_walk_by_ear_gets_no_picture_and_leaves_the_real_list_alone(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    before = ctx.space.book.read_text()
    seen: list[Request] = []
    results = pipeline.build(ctx, modules.picks("by-ear"), llm=walker(seen), device=phone())
    moves = [r for r in seen if "you are blind" in r.system.lower()]
    assert moves
    assert all(r.images == () for r in moves)                # never a picture
    assert "[0] Search, button" in moves[0].prompt           # only what is read out
    assert "Donate" not in moves[0].prefix                   # only completed journeys are walked
    blind = of(results, "search", "by-ear")
    assert (blind["verdict"], blind["facts"]["moves"]) == ("no problem found", 2)
    assert list(results["journeys"]) == ["search"]
    assert ctx.space.book.read_text() == before              # the real list was not touched
    assert not ctx.space.runs.exists()                       # nor the real runs
    assert ctx.space.walk("by-ear").runs.is_dir()


def test_a_walk_under_a_setting_sets_it_and_puts_it_back(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    results = pipeline.build(ctx, modules.picks("layout"), llm=walker([]), device=device)
    assert ("system", "font_scale", "2.0") in device.setting_log
    assert device.get_setting("system", "font_scale") == ""          # as it was: not set
    large = of(results, "search", "layout")
    assert (large["verdict"], large["walk"], large["facts"]["screens"]) == (
        "no problem found", "large-text", 2)         # the fake model reports nothing


def test_the_second_pass_watches_each_new_kind_of_screen_for_motion(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    stop = ctx.space.root / "stop"
    stop.write_text("")                                      # a stale stop request is cleared:
    os.utime(stop, (ctx.began - 60, ctx.began - 60))         # asked before the command began
    results = pipeline.build(ctx, modules.picks("motion"), llm=walker([]), device=phone())
    motion = of(results, "search", "motion")
    assert motion["verdict"] == "no problem found"
    assert "screens watched for movement" in motion["summary"]
    run = ctx.space.captures.latest_run()                    # the pass along the saved route
    assert run is not None
    watched = [s for s in read_steps(run) if s["probe"]]
    assert watched
    assert all(s["journey_id"] for s in watched)             # only screens of a journey
    assert "motion" in read_probe(run, watched[0]["probe"])
    assert json.loads(run.meta.read_text())["extra"]["captured"] == ["motion"]
    assert not ctx.space.walk("motion").runs.exists()        # there is no walk of its own


def test_one_build_makes_each_walk_once_and_shares_it(tmp_path: Path) -> None:
    """Three modules on the light walk need one light walk; it is saved and used again."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("keys,words,colours"), llm=walker([]), device=device)
    assert device.inputs.count("launch") >= 1
    assert len(list(ctx.space.walk("light").runs.iterdir())) == 1
    launches = len(device.inputs)
    again = pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=device)
    assert len(device.inputs) == launches                    # the saved walk: no phone
    assert of(again, "search", "keys")["verdict"] == "no problem found"
    never = pipeline.build(ctx, modules.picks("colours:dark"), llm=walker([]), device=device,
                           walk=False)
    assert of(never, "search", "colours:dark")["verdict"] == "not checked"
    assert len(device.inputs) == launches


def speaks_french(device: FakePhone) -> FakePhone:
    """The app has French: its words change with its language."""
    french = {"Search": "Rechercher", "Settings": "Paramètres", "Moon": "Lune"}
    observe = device.observe

    def observed(*args: Any, **more: Any) -> Observation:
        seen = observe(*args, **more)
        if device.language != "fr":
            return seen
        return replace(seen, elements=tuple(
            replace(e, text=french.get(e.text, e.text)) for e in seen.elements))

    device.observe = observed                                # type: ignore[method-assign]
    return device


def test_another_language_is_photographed_and_nothing_is_pressed_in_it(
        tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = speaks_french(phone())
    pressed_in: list[str] = []
    tap = device.tap

    def watched(x: int, y: int) -> None:
        pressed_in.append(device.language)
        tap(x, y)

    device.tap = watched                                     # type: ignore[method-assign]
    seen: list[Request] = []
    results = pipeline.build(ctx, modules.picks("localization:fr"), llm=walker(seen),
                             device=device)
    found = of(results, "search", "localization:fr")
    assert (found["verdict"], found["facts"]["language"]) == ("no problem found", "fr")
    languages = [change for change in device.setting_log if change[0] == "language"]
    assert languages                                         # each new screen: set, and put back
    assert languages[0::2] == [("language", WIKI, "fr")] * (len(languages) // 2)
    assert languages[1::2] == [("language", WIKI, "")] * (len(languages) // 2)
    assert pressed_in                                        # the walk did press things
    assert set(pressed_in) == {""}                           # never while the app was in French
    told = [r for r in seen if "set to the language" in r.prompt]
    assert told
    assert all('"fr"' in r.prompt for r in told)
    assert device.language == ""                             # and the language was put back
    assert not ctx.space.walk("language=fr").runs.exists()   # no walk in French at all
    run = ctx.space.captures.latest_run()
    assert run is not None
    shown = [s["variants"]["language=fr"] for s in read_steps(run) if s.get("variants")]
    assert shown
    assert all((run.root / files["shot"]).exists() for files in shown)


def test_an_app_with_no_ids_can_be_shown_in_another_language_too(tmp_path: Path) -> None:
    """Nothing is pressed in the other language, so nothing has to be told apart there."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    bare = FakePhone([
        FakeScreen("home", [el(0, "Search", focusable=True, package=WIKI)],
                   showing=("MainActivity",), taps={"Search": "search"}, foreground=WIKI),
        FakeScreen("search", [el(0, "Moon", focusable=True, package=WIKI)], foreground=WIKI),
    ], start="home", package=WIKI)
    results = pipeline.build(ctx, modules.picks("localization:fr"), llm=walker([]), device=bare)
    assert of(results, "search", "localization:fr")["verdict"] == "no problem found"
    assert ("language", WIKI, "fr") in bare.setting_log
    assert bare.language == ""


def test_what_is_captured_is_not_a_walk_of_its_own(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    for kind in ("dark", "large-text", "language=fr", "motion"):
        with pytest.raises(ConfigError, match="is not walked: the second pass captures it"):
            pipeline.walk_for_modules(ctx, kind, ("search",), llm=walker([]), device=phone())
    assert pipeline.capture_names("") == ()                  # nothing, unless asked
    assert pipeline.capture_names("none") == ()
    assert pipeline.capture_names("dark, language=ar") == ("dark", "language=ar")
    for wrong in ("by-ear", "sideways", "language="):
        with pytest.raises(ConfigError, match="cannot capture"):
            pipeline.capture_names(wrong)


def test_one_second_pass_serves_every_module_that_needs_another_way_of_seeing(
        tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    seen: list[Request] = []
    results = pipeline.build(ctx, modules.picks("keys,colours:dark,layout,motion"),
                             llm=walker(seen), device=device)
    assert device.inputs.count("close") == 2                 # the walk, and one second pass
    assert len(list(ctx.space.walk("light").runs.iterdir())) == 1
    assert len(list(ctx.space.captures.runs.iterdir())) == 1
    for other in ("dark", "large-text", "motion"):
        assert not ctx.space.walk(other).runs.exists()
    light = ctx.space.walk("light").latest_run()
    assert light is not None
    assert not any(s.get("variants") or s["probe"] for s in read_steps(light))   # untouched
    assert "captures" not in json.loads(light.meta.read_text())["extra"]
    run = ctx.space.captures.latest_run()
    assert run is not None
    meta = json.loads(run.meta.read_text())
    assert meta["extra"]["captured"] == ["dark", "large-text", "motion"]
    assert meta["extra"]["captures"]["dark"]["taken"] >= 1
    assert meta["extra"]["captures"]["dark"]["lost"] == 0
    for pick, walk, source in (("keys", "light", light), ("colours:dark", "dark", run),
                               ("layout", "large-text", run), ("motion", "motion", run)):
        found = of(results, "search", pick)
        assert found["verdict"] != "not checked", pick
        assert (found["walk"], found["run"]) == (walk, source.root.name)
    # and again with nothing new to walk: no phone
    launches = len(device.inputs)
    pipeline.build(ctx, modules.picks("colours:dark,layout"), llm=walker([]), device=device)
    assert len(device.inputs) == launches


def test_the_second_pass_follows_the_saved_walk_and_asks_no_moves(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=device)   # a light walk
    first = ctx.space.walk("light").latest_run()
    assert first is not None
    seen: list[Request] = []
    results = pipeline.build(ctx, modules.picks("colours:dark"), llm=walker(seen), device=device)
    moves = [r for r in seen if "The journey you are walking" in r.prompt]
    assert moves == []                                       # its moves are followed, not asked
    assert ctx.space.walk("light").latest_run() == first     # the walk itself is not redone
    again = ctx.space.captures.latest_run()
    assert again is not None
    assert json.loads(again.meta.read_text())["extra"]["replayed_moves"] >= 1
    assert of(results, "search", "colours:dark")["run"] == again.root.name


def test_a_screen_that_closes_when_a_setting_is_switched_is_left_to_the_agent(
        tmp_path: Path) -> None:
    """Switching a setting makes an app draw its screen again; a few screens do not come
    back (an open menu closes). Code presses nothing to bring one back: it cannot tell a
    menu the switch closed from a message that went away by itself, and a second press of
    "Save" would undo it. The agent is told, looks, and here opens the screen again."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    put_back = device.set_night_mode

    def jumpy(value: str) -> None:
        put_back(value)
        if value == "no" and device.current == "search":
            device._go("home")                               # the search screen closed

    device.set_night_mode = jumpy                            # type: ignore[method-assign]
    seen: list[Request] = []
    model = walker(seen)
    usual = model._answer

    def answer(request: Request) -> dict[str, Any] | Exception:
        reply = usual(request)
        if "photographed in other settings" in request.prompt and isinstance(reply, dict):
            reply = {**reply, "screen": "Home", "journey_state": "working",
                     "action": {**reply["action"], "type": "tap", "element": 0}}
        return reply

    model._answer = answer
    results = pipeline.build(ctx, modules.picks("colours:dark"), llm=model, device=device)
    run = ctx.space.captures.latest_run()
    assert run is not None
    captures = json.loads(run.meta.read_text())["extra"]["captures"]
    assert captures["closed"] == 1
    told = [r for r in seen if "photographed in other settings" in r.prompt]
    assert len(told) == 1                                    # the agent was told, once
    assert device.inputs.count("tap 540,350") == 3           # the walk; the pass; the agent
    for space in (ctx.space.walk("light"), ctx.space.captures):
        book = json.loads(space.book.read_text())
        assert [j["status"] for j in book["journeys"]] == ["completed"]
    assert of(results, "search", "colours:dark")["verdict"] == "no problem found"


def test_a_phone_that_cannot_be_put_back_ends_the_walk(tmp_path: Path) -> None:
    """A setting switched for a picture that cannot be switched back leaves the phone in
    another language, text size or theme. Nothing more is pressed on it: the pass ends,
    and says what to set by hand."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=device)   # a light walk
    switch = device.set_night_mode

    def stuck(value: str) -> None:
        if value == "no" and device.night == "yes":
            raise DeviceError("no answer in 30 s")           # dark mode will not go off
        switch(value)

    device.set_night_mode = stuck                            # type: ignore[method-assign]
    before = len(device.inputs)
    with pytest.raises(NotRestoredError, match="set by hand"):   # the command says so too
        pipeline.build(ctx, modules.picks("colours:dark"), llm=walker([]), device=device)
    run = ctx.space.captures.latest_run()
    assert run is not None
    stopped = json.loads(run.meta.read_text())["stopped"]
    assert stopped.startswith("failed: the phone could not be put back")
    assert "dark mode back to no" in stopped
    pressed = [i for i in device.inputs[before:] if i.startswith(("tap", "type", "swipe"))]
    assert pressed == []                                     # the first capture ended it


def test_an_unknown_walk_module_or_journey_is_refused(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    with pytest.raises(ConfigError, match="unknown walk"):
        pipeline.walk_for_modules(ctx, "sideways", ("search",), llm=walker([]), device=phone())
    with pytest.raises(ConfigError, match=r"\bnope\b"):
        pipeline.build(ctx, modules.picks("by-ear"), ("nope",), llm=walker([]), device=phone())
    with pytest.raises(ConfigError, match="unknown module 'sideways'"):
        modules.picks("sideways")
    with pytest.raises(ConfigError, match="cannot judge a 'dark' walk"):
        modules.picks("keys:dark")
    with pytest.raises(ConfigError, match="needs a value"):
        modules.picks("localization")


def test_a_walk_for_modules_adds_nothing_to_the_list(tmp_path: Path) -> None:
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

    results = pipeline.build(ctx, modules.picks("by-ear"),
                             llm=FakeLLM(answer, clock, seconds=1), device=phone())
    assert list(results["journeys"]) == ["search"]
    scratch = json.loads(ctx.space.walk("by-ear").book.read_text())
    assert [j["id"] for j in scratch["journeys"]] == ["search"]


# ---- the commands -------------------------------------------------------------------------------
def test_the_use_command_runs_one_module_on_one_screenshot(tmp_path: Path, monkeypatch: Any,
                                                           capsys: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    assert main(["use", "keys", "--png", str(tmp_path / "missing.png")]) == 2
    (tmp_path / "shot.png").write_bytes(PNG)
    (tmp_path / "bad.json").write_text("not json")
    assert main(["use", "keys", "--png", str(tmp_path / "shot.png"),
                 "--tree", str(tmp_path / "bad.json")]) == 2
    assert main(["use", "nope", "--png", str(tmp_path / "shot.png")]) == 2
    assert main(["use", "motion", "--png", str(tmp_path / "shot.png")]) == 2   # walks only
    (tmp_path / "home.json").write_text(json.dumps(screen_to_dict(HOME)))
    capsys.readouterr()
    assert main(["use", "keys", "--png", str(tmp_path / "shot.png"),
                 "--tree", str(tmp_path / "home.json"), "--json"]) == 0        # no model needed
    result = json.loads(capsys.readouterr().out)
    assert result["verdict"] == "no problem found"
    assert main(["use", "keys", "--png", str(tmp_path / "shot.png")]) == 0
    assert "not checked" in capsys.readouterr().out          # a picture alone is not enough


def test_the_modules_command_lists_what_can_be_picked(capsys: Any) -> None:
    assert main(["modules"]) == 0
    text = capsys.readouterr().out
    for line in ("reader", "by-ear", "colours:dark", "localization:CODE", "journey build APP",
                 "journey use colours"):
        assert line in text, line
    assert main(["modules", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [m["key"] for m in listed] == [m.key for m in modules.ALL]


def test_the_build_and_scorecard_commands(tmp_path: Path, monkeypatch: Any,
                                          capsys: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    assert main(["scorecard", "wikipedia"]) == 2             # nothing judged yet: says so
    assert main(["build", "wikipedia", "--with", "keys"]) == 2          # no journeys yet
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    app_with_run(space.root)
    write_json(space.book, {"app": APP.id, "platform": "android", **BOOK})
    assert main(["build", "wikipedia", "--with", "nope"]) == 2
    capsys.readouterr()
    assert main(["build", "wikipedia", "--with", "keys", "--no-walk"]) == 0   # no model, no phone
    out = capsys.readouterr().out
    assert "Open the menu: Keyboard: fails" in out
    assert "build: 2 journeys have results" in out
    assert main(["scorecard", "wikipedia", "--save", str(tmp_path / "card.md")]) == 0
    text = (tmp_path / "card.md").read_text()
    assert text.startswith("# Accessibility scorecard: Wikipedia")
    assert "| 2.1.1 Keyboard | A |" in text
    capsys.readouterr()
    assert main(["scorecard", "wikipedia", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["fails"] >= 1


def test_build_and_scorecard_end_with_a_warning_when_a_result_is_out_of_date(
        tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    app_with_run(space.root)
    write_json(space.book, {"app": APP.id, "platform": "android", **BOOK})
    assert main(["build", "wikipedia", "--with", "keys", "--no-walk"]) == 0
    assert "older walk" not in capsys.readouterr().err
    scratch_walk(space, "light", "run-2", {"search": {"status": "completed"}}, ("search",))
    assert main(["scorecard", "wikipedia", "--json"]) == 0
    out, err = capsys.readouterr()
    json.loads(out)                                          # the JSON is left clean
    # it names the module: a plain build runs only the default ones, and would not clear it
    assert err.strip() == ("1 result was judged on an older walk: run `journey build "
                           "wikipedia --with keys` again")
    assert main(["build", "wikipedia", "--with", "keys", "--no-walk"]) == 0
    assert "older walk" not in capsys.readouterr().err       # built again: current


# ---- which walk is judged ---------------------------------------------------------------------
def scratch_walk(space: AppSpace, kind: str, run_id: str, statuses: dict[str, dict[str, str]],
                 steps_of: tuple[str, ...]) -> RunSpace:
    """A walk made for the modules, saved the way the pipeline saves one."""
    source = space.run("run-1")
    run = space.walk(kind).run(run_id)
    (run.root / "shots").mkdir(parents=True)
    for file in (source.root / "shots").iterdir():
        (run.root / "shots" / file.name).write_bytes(file.read_bytes())
    lines = [line for line in source.steps.read_text().splitlines()
             if json.loads(line)["journey_id"] in steps_of]
    run.steps.write_text("\n".join(lines) + "\n" if lines else "")
    builder.save_walk(run, {"journeys": [{"id": j, **more} for j, more in statuses.items()]})
    return run


def second_pass(space: AppSpace, run_id: str, statuses: dict[str, dict[str, str]],
                steps_of: tuple[str, ...], ways: tuple[str, ...] = ("dark",)) -> RunSpace:
    """A second pass along the light route (`walks/capture/`), saved the way the pipeline
    saves one: each screen also kept every way in `ways` (a dark one near black, as a phone
    in night mode shows it)."""
    run = scratch_walk(space, CAPTURE_WALK, run_id, statuses, steps_of)

    def kept(step: dict[str, Any], way: str) -> dict[str, str]:
        shot = step["shot"].replace(".png", f".{way}.png")
        (run.root / shot).write_bytes(DARK_PNG if way == "dark" else PNG)
        return {"shot": shot, "tree": step["tree"]}

    steps = [{**s, "variants": {w: kept(s, w) for w in ways}} for s in read_steps(run)]
    run.steps.write_text("".join(json.dumps(s) + "\n" for s in steps))
    write_json(run.meta, {"run_id": run_id, "extra": {"captured": list(ways)}})
    return run


def test_a_plain_walk_that_was_stopped_does_not_replace_a_finished_one(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    scratch_walk(space, "light", "run-2",
                 {"search": {"status": "partial", "stopped_by": "interrupted"}}, ("search",))
    kept = builder.material(space, LIGHT, BOOK["journeys"][0])
    assert kept is not None
    assert kept.run == "run-1"                               # the finished ordinary run
    scratch_walk(space, "light", "run-3", {"search": {"status": "completed"}}, ("search",))
    newer = builder.material(space, LIGHT, BOOK["journeys"][0])
    assert newer is not None
    assert newer.run == "run-3"                              # a whole newer walk does replace it


def test_a_walk_made_again_that_missed_a_journey_is_not_answered_from_the_old_one(
        tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    second_pass(space, "run-2", {"search": {"status": "completed"},
                                 "menu": {"status": "completed"}}, ("search", "menu"))

    def walker(walk: str, ids: Any, plain: Any) -> dict[str, str]:
        if walk == "dark":                                   # the new pass reaches only "menu"
            second_pass(space, "run-3", {"menu": {"status": "completed"}}, ("menu",))
        return {}

    results = builder.build(space, BOOK, modules.picks("colours:dark"), RULES,
                            Tools(model()), walker=walker, rewalk=True)
    search, menu = of(results, "search", "colours:dark"), of(results, "menu", "colours:dark")
    assert (search["verdict"], search["run"]) == ("not checked", "")
    assert "did not reach this journey" in search["summary"]
    assert menu["run"] == "run-3"


def test_a_run_that_is_gone_does_not_lend_its_status_to_another(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    moved = {**BOOK["journeys"][0], "run_id": "run-that-was-deleted"}
    assert builder.material(space, LIGHT, moved) is None


def test_damaged_files_are_not_checked_not_a_crash(tmp_path: Path) -> None:
    space, run = app_with_run(tmp_path)
    (run.root / "shots" / "0003.json").write_text("{ this is not json")
    results = run_modules(space, "keys", model())
    # the others are still judged
    assert of(results, "search", "keys")["verdict"] == "no problem found"
    assert of(results, "menu", "keys")["verdict"] == "not checked"
    for damaged in ("[]", "not json at all", json.dumps({"journeys": []})):
        space.results.write_text(damaged)
        assert builder.read_results(space) == {}
    space.results.write_bytes(b"\xff\xfe not text")
    assert builder.read_results(space) == {}
    odd = {"journeys": {"search": {"name": "S", "results": {
        "x": {"verdict": "fails"}, "y": "nonsense",
        "keys": {"module": "keys", "verdict": "fails", "findings": [{"kind": "unreachable"}]}}}}}
    card = builder.scorecard(odd, RULES)
    assert {r.id: r.status for r in card.rows}["2.1.1"] == "fails"   # the real one still counts


def test_colours_without_pillow_says_so_and_calls_nothing_fine(tmp_path: Path,
                                                               monkeypatch: Any) -> None:
    space, _ = app_with_run(tmp_path)
    monkeypatch.setattr("a11y_lens.colors.module.can_measure", lambda: False)
    asked = model()
    results = run_modules(space, "colours", asked)
    found = of(results, "search", "colours")
    assert found["verdict"] == "not checked"
    assert "Pillow" in found["summary"]
    assert asked.requests == []
    rows = {r["id"]: r["status"] for r in results["scorecard"]["rows"]}
    assert rows["1.4.3"] == "not checked"                    # no rule is cleared by it


def test_a_stop_asked_during_one_walk_also_stops_the_walks_after_it(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    (ctx.space.root / "stop").write_text("stop")
    device = phone()
    left = pipeline.walk_for_modules(ctx, "by-ear", ("search",), llm=walker([]),
                                     device=device, first=False)
    assert left == {"search": pipeline.STOPPED}
    assert device.inputs == []                           # the phone was not touched
    assert ctx.stop_requested()                          # and the request still stands
    # the first walk of a command starts clean: an old request is not about it
    assert pipeline.walk_for_modules(ctx, "by-ear", ("search",), llm=walker([]),
                                     device=phone()) == {}
    assert not ctx.stop_requested()


def test_a_stop_asked_while_a_build_plans_is_not_cleared_by_its_first_walk(
        tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    began = time.time() - 5                              # the build began, then a stop
    (ctx.space.root / "stop").write_text("stop")
    device = phone()
    stopped, left = pipeline._walk_for_modules(ctx, "by-ear", ("search",), llm=walker([]),
                                               device=device, began=began)
    assert stopped == "stopped by a person"
    assert left == {"search": pipeline.STOPPED}
    assert device.inputs == []
    assert ctx.stop_requested()


def test_a_stop_asked_in_an_earlier_stage_of_the_command_stops_the_build(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    stop = ctx.space.root / "stop"
    stop.write_text("", encoding="utf-8")
    os.utime(stop, (ctx.began + 1, ctx.began + 1))           # asked after the command began
    asked: list[bool] = []

    def build(*args: Any) -> dict[str, Any]:
        asked.append(args[-1]())                             # should_stop
        return {"journeys": {}, "scorecard": {"counts": {}}}

    monkeypatch.setattr(builder, "build", build)
    monkeypatch.setattr(time, "time", lambda: ctx.began + 5)
    pipeline.build(ctx, [], walk=False)
    assert asked == [True]


def test_walking_everything_again_forgets_nothing_when_the_phone_cannot_walk(
        tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    before = ctx.space.book.read_text()
    elsewhere = phone()
    elsewhere.package = "org.other"                      # the app is not on this phone
    with pytest.raises(ConfigError, match="not installed"):
        pipeline.explore(ctx, rewalk=True, llm=walker([]), device=elsewhere)
    assert ctx.space.book.read_text() == before


def test_the_phone_is_checked_without_walking(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    pipeline.check_phone(ctx, device=phone())            # the app is there: nothing to say
    with pytest.raises(ConfigError, match="no snapshot named 'clean'"):
        pipeline.check_phone(ctx, snapshot="clean", device=phone())
    elsewhere = phone()
    elsewhere.package = "org.other"
    with pytest.raises(ConfigError, match="not installed"):
        pipeline.check_phone(ctx, device=elsewhere)


def test_no_walk_starts_unless_the_phone_and_the_app_are_in_english(tmp_path: Path) -> None:
    """The guard reads English words: a walk in another language is refused before
    anything is pressed or thrown away, and nothing on the phone is changed."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    before = ctx.space.book.read_text()
    french = phone()
    french.locale = "fr-FR"
    with pytest.raises(ConfigError, match=r"emulator-test is set to fr-FR.*Languages"):
        pipeline.check_phone(ctx, device=french)
    with pytest.raises(ConfigError, match="set to fr-FR"):
        pipeline.explore(ctx, rewalk=True, llm=walker([]), device=french)
    with pytest.raises(ConfigError, match="set to fr-FR"):
        pipeline.walk_for_modules(ctx, LIGHT, ("search",), llm=walker([]), device=french)
    own = phone()
    own.language = "de"                                  # the app alone, set to German
    with pytest.raises(ConfigError, match=rf"{WIKI} is set to its own language \(de\).*"
                                          rf"set-app-locales {WIKI}"):
        pipeline.check_phone(ctx, device=own)
    with pytest.raises(ConfigError, match="its own language"):
        pipeline.explore(ctx, rewalk=True, llm=walker([]), device=own)
    with pytest.raises(ConfigError, match="its own language"):
        pipeline.walk_for_modules(ctx, LIGHT, ("search",), llm=walker([]), device=own)
    unread = phone()
    unread.locale = ""
    with pytest.raises(ConfigError, match="could not read the language"):
        pipeline.check_phone(ctx, device=unread)
    for refused in (french, own, unread):
        assert "launch" not in refused.inputs            # nothing pressed
        assert refused.setting_log == []                 # nothing changed
    assert ctx.space.book.read_text() == before          # nothing thrown away
    english = phone()
    english.locale, english.language = "en-GB", "en-US,fr"  # English first: fine
    pipeline.check_phone(ctx, device=english)
    english.language = None                              # an old phone: the app follows it
    pipeline.check_phone(ctx, device=english)


def test_a_snapshots_language_is_checked_once_the_walk_loads_it(tmp_path: Path) -> None:
    """`journey run` cannot know a snapshot's language without loading it; the walk does
    load it, and checks then."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    french = phone()
    french.locale = "fr-FR"
    french.saved = ["clean"]
    pipeline.check_phone(ctx, snapshot="clean", device=french)   # the phone is not loaded
    assert "load clean" not in french.inputs
    with pytest.raises(ConfigError, match="set to fr-FR"):
        pipeline.walk_for_modules(ctx, LIGHT, ("search",), llm=walker([]), device=french,
                                  snapshot="clean")
    assert french.inputs.count("load clean") == 1
    assert "launch" not in french.inputs                 # loaded, then nothing pressed


def test_a_build_writes_down_its_plan_and_how_far_it_got(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    pipeline.build(ctx, modules.picks("colours:dark"), llm=walker([]), device=phone())
    record = json.loads(ctx.space.activity.read_text())
    assert (record["command"], record["title"], record["state"]) == ("build", "Modules run",
                                                                     "done")
    assert [(s["key"], s["label"], s["status"]) for s in record["steps"]] == [
        ("walk:light", "Light walk", "done"),
        ("walk:capture", "Second pass (pictures)", "done"), ("judge", "Modules", "done")]
    judge = record["steps"][-1]
    assert (judge["done"], judge["total"]) == (1, 1)         # the one walked journey
    assert record["ended_at"] >= record["started_at"]
    # a command that could not start says so in its record too
    elsewhere = phone()
    elsewhere.package = "org.other"
    with pytest.raises(ConfigError, match="not installed"):
        pipeline.explore(ctx, llm=walker([]), device=elsewhere)
    failed = json.loads(ctx.space.activity.read_text())
    assert (failed["command"], failed["state"]) == ("explore", "failed")
    assert "not installed" in failed["outcome"]


# ---- the theme a walk was made in --------------------------------------------------------------
def test_every_walk_sets_the_phones_theme_and_puts_it_back(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    device.night = "yes"                                     # how the phone happens to be
    pipeline.build(ctx, modules.picks("colours:dark"), llm=walker([]), device=device)
    nights = [value for kind, _, value in device.setting_log if kind == "night"]
    assert nights[0] == "no"                                 # the walk is a light walk
    middle = nights[1:-1]
    # each screen: dark, then back; a "no" on its own is light mode set again after the
    # app was put back between journeys
    shown = [v for i, v in enumerate(middle) if v == "yes" or (i and middle[i - 1] == "yes")]
    assert shown == ["yes", "no"] * (len(shown) // 2)
    assert "yes" in shown
    assert nights[-1] == "yes"                               # and the phone as it was
    assert device.night == "yes"


def test_colours_are_not_judged_on_a_walk_the_app_made_in_the_wrong_theme(
        tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    run = scratch_walk(space, "light", "run-2", {"search": {"status": "completed"}}, ("search",))
    write_json(run.meta, {"run_id": "run-2", "extra": {
        "theme": {"wanted": "light", "seen": "dark", "switched": 0}}})
    found = builder.material(space, LIGHT, BOOK["journeys"][0])
    assert found is not None
    assert (found.walked.theme, found.walked.theme_seen, found.walked.wrong_theme) == (
        "light", "dark", "dark")
    results = run_modules(space, "colours,keys", model())
    colours = of(results, "search", "colours")
    assert colours["verdict"] == "not checked"
    assert "stayed in its dark theme" in colours["summary"]
    assert of(results, "search", "keys")["verdict"] != "not checked"     # a theme changes no key
    # a walk that kept to its theme, or one from before themes were recorded, is judged
    write_json(run.meta, {"run_id": "run-2", "extra": {
        "theme": {"wanted": "light", "seen": "light", "switched": 1}}})
    kept = builder.material(space, LIGHT, BOOK["journeys"][0])
    assert kept is not None
    assert kept.walked.wrong_theme == ""


def test_a_way_of_seeing_that_could_not_be_shown_is_not_judged_on_the_light_screens(
        tmp_path: Path) -> None:
    """A phone that cannot set one app's language takes no picture in French. The light
    screens are never put in their place: nothing was seen in French, so it is not checked."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    device.language = None                                   # this phone cannot say or set it
    results = pipeline.build(ctx, modules.picks("localization:fr"), llm=walker([]),
                             device=device)
    run = ctx.space.captures.latest_run()
    assert run is not None
    meta = json.loads(run.meta.read_text())["extra"]
    assert meta["captures"]["language=fr"]["taken"] == 0
    assert meta["captures"]["language=fr"]["failed"] >= 1
    found = builder.material(ctx.space, "language=fr", {"id": "search"})
    assert found is not None
    assert not found.usable                                  # no screen in French: none at all
    assert all(step.screen is None and step.picture is None for step in found.walked.steps)
    assert of(results, "search", "localization:fr")["verdict"] == "not checked"


def test_pictures_kept_along_the_light_route_say_nothing_about_how_a_walk_would_end() -> None:
    """Nothing is walked in dark mode: a second pass that ended early ended in light mode.
    That is not a finding against dark mode."""
    light = Walked("search", "Search", ended="completed")
    dark = Walked("search", "Search", ended="blocked", outcome="the drawer closed",
                  walk="dark", reference=light, captured=True)
    assert stuck(dark, "dark_stuck") is None
    assert "the pass that photographed the screens ended early" in cut_short(dark)
    by_ear = Walked("search", "Search", ended="blocked", walk="by-ear", reference=light)
    assert stuck(by_ear, "blind_stuck") is not None          # a walk of its own still counts


def test_a_walk_stopped_halfway_does_not_hide_the_finished_one_before_it(
        tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=device)
    whole = ctx.space.walk("light").latest_run()
    assert whole is not None
    half = ctx.space.walk("light").run("99991231T000000Z")   # a newer walk, stopped mid-way
    (half.root / "shots").mkdir(parents=True)
    first = read_steps(whole)[0]
    for name in (first["shot"], first["tree"]):
        (half.root / name).write_bytes((whole.root / name).read_bytes())
    half.steps.write_text(json.dumps(first) + "\n")
    builder.save_walk(half, {"journeys": [{"id": "search", "status": "partial",
                                           "stopped_by": "interrupted"}]})
    found = builder.material(ctx.space, LIGHT, {"id": "search"})
    assert found is not None
    assert (found.run, found.walked.ended) == (whole.root.name, "completed")


def test_a_walk_left_over_from_before_second_passes_is_never_judged_in_place_of_one(
        tmp_path: Path) -> None:
    """Dark mode used to be walked: such walks may still be under walks/dark. They were not
    made along the route the modules compare with, so they are used only where no second
    pass ever kept pictures of that journey, and never in place of one, however new."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=device)   # a light walk
    light = ctx.space.walk("light").latest_run()
    assert light is not None
    old = ctx.space.walk("dark").run("99991231T000000Z")     # left over, and newer by its name
    shutil.copytree(light.root, old.root)
    builder.save_walk(old, {"journeys": [{"id": "search", "status": "completed"}]})
    found = builder.material(ctx.space, "dark", {"id": "search"})
    assert found is not None
    assert found.run == old.root.name                        # nothing else to go by: it is used
    results = pipeline.build(ctx, modules.picks("colours:dark,localization:fr"),
                             llm=walker([]), device=device)
    second = ctx.space.captures.latest_run()
    assert second is not None
    for pick in ("colours:dark", "localization:fr"):         # one pass, judged by both
        assert of(results, "search", pick)["run"] == second.root.name, pick
    again = builder.material(ctx.space, "dark", {"id": "search"})
    assert again is not None
    assert again.run == second.root.name


def test_pictures_older_than_the_light_walk_are_taken_again(tmp_path: Path) -> None:
    """A second pass kept along a route walked again since is out of date: the build makes
    a new one, unless it may not walk (then it judges what is saved and says so)."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    pipeline.build(ctx, modules.picks("colours:dark"), llm=walker([]), device=phone())
    second = ctx.space.captures.latest_run()
    light = ctx.space.walk("light").latest_run()
    assert second is not None
    assert light is not None
    book = json.loads(ctx.space.book.read_text())
    asked: list[tuple[str, list[str]]] = []

    def walk(kind: str, ids: Any, plain: Any) -> dict[str, str]:
        asked.append((kind, list(ids)))
        return {}

    def build(**more: Any) -> dict[str, Any]:
        return builder.build(ctx.space, book, modules.picks("colours:dark"), RULES,
                             Tools(model()), **more)

    build(walker=walk)
    assert asked == []                                       # the pictures are current
    newer = ctx.space.walk("light").run("99991231T000000Z")  # the journey is walked again
    shutil.copytree(light.root, newer.root)
    results = build(walker=None)                             # --no-walk: judged, but out of date
    assert of(results, "search", "colours:dark")["run"] == second.root.name
    assert builder.mark_judged_on(ctx.space, results, book) == 1
    build(walker=walk)
    assert asked == [("dark", ["search"])]                   # a new second pass is asked for


def test_a_separate_walk_older_than_the_light_walk_is_walked_again_and_then_current(
        tmp_path: Path) -> None:
    """A walk under walks/dark made before the journey's light walk was made again is out
    of date like old pictures are: the build makes it again (a second pass) for that journey
    only, judges the new one, and then nothing is out of date. Without a walker it is judged
    as it is, and said to be out of date."""
    space, _ = app_with_run(tmp_path)                        # the light walk: run-1
    scratch_walk(space, "dark", "run-0", {"search": {"status": "completed"}}, ("search",))
    scratch_walk(space, "dark", "run-2", {"menu": {"status": "completed"}}, ("menu",))
    asked: list[tuple[str, list[str]]] = []

    def walk(kind: str, ids: Any, plain: Any) -> dict[str, str]:
        asked.append((kind, list(ids)))
        second_pass(space, "run-3", {j: {"status": "completed"} for j in ids}, tuple(ids))
        return {}

    results = run_modules(space, "colours:dark")             # --no-walk: judged, out of date
    assert (of(results, "search", "colours:dark")["run"],
            of(results, "menu", "colours:dark")["run"]) == ("run-0", "run-2")
    assert builder.mark_judged_on(space, results, BOOK) == 1
    assert of(results, "search", "colours:dark")["out_of_date_why"] == \
        "the journey was walked again since"
    said: list[str] = []
    results = run_modules(space, "colours:dark", walker=walk, say=said.append)
    assert asked == [("dark", ["search"])]                   # the current one is not walked
    assert said[-1].startswith("modules: 1 judged, 1 kept as current")
    assert (of(results, "search", "colours:dark")["run"],
            of(results, "menu", "colours:dark")["run"]) == ("run-3", "run-2")
    assert builder.mark_judged_on(space, results, BOOK) == 0
    llm = model()
    run_modules(space, "colours:dark", llm, walker=walk)
    assert asked == [("dark", ["search"])]                   # nothing more to walk or judge
    assert llm.requests == []


def test_a_build_and_the_out_of_date_mark_agree_on_every_kind_of_walk(tmp_path: Path) -> None:
    """A walk the build would keep is never called out of date, and one it would make
    again always is: for the light walk, pictures, a walk of its own, and none at all."""
    space, _ = app_with_run(tmp_path)                        # the light walk: run-1
    book = {"journeys": [*BOOK["journeys"], {"id": "unwalked", "status": "completed"}]}

    def agree(walk: str, journey: dict[str, Any]) -> bool:
        found = builder.material(space, walk, journey)
        results = {"journeys": {journey["id"]: {"results": {"pick": {
            "walk": walk, "run": found.run if found is not None else ""}}}}}
        stale = builder.mark_judged_on(space, results, book)
        keep = current(space, walk, journey)
        assert keep == (found is not None and found.usable and not stale), (walk, journey)
        return keep

    def kept() -> set[tuple[str, str]]:
        """Every walk the build would keep, checking on each that the two agree."""
        return {(walk, j["id"]) for walk in (LIGHT, "dark", "large-text", "by-ear")
                for j in book["journeys"] if agree(walk, j)}

    light = {(LIGHT, "search"), (LIGHT, "menu")}
    assert kept() == light                                   # nothing else saved
    second_pass(space, "run-0", {"search": {"status": "completed"}}, ("search",))
    scratch_walk(space, "dark", "run-0", {"menu": {"status": "completed"}}, ("menu",))
    scratch_walk(space, "by-ear", "run-0", {"search": {"status": "completed"}}, ("search",))
    assert kept() == light                                   # all older than the light walk
    second_pass(space, "run-2", {"search": {"status": "completed"}}, ("search",),
                ways=("large-text",))
    scratch_walk(space, "dark", "run-2", {"menu": {"status": "completed"}}, ("menu",))
    scratch_walk(space, "by-ear", "run-2", {"menu": {"status": "completed"}}, ("menu",))
    assert kept() == light | {("large-text", "search"), ("dark", "menu"), ("by-ear", "menu")}
    scratch_walk(space, "light", "run-3", {"menu": {"status": "completed"}}, ("menu",))
    assert kept() == light | {("large-text", "search")}     # menu was walked again since


# ---- which walk each result was judged on -----------------------------------------------------
def test_each_result_says_which_walk_it_was_judged_on_and_whether_that_is_out_of_date(
        tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    results = run_modules(space, "keys")
    assert builder.mark_judged_on(space, results, BOOK) == 0
    keys = of(results, "search", "keys")
    assert (keys["run"], keys["judged_on"], keys["out_of_date"], keys["out_of_date_why"]) == (
        "run-1", "the light walk", False, "")
    # the journey is walked again: what was judged on the walk before is out of date
    scratch_walk(space, "light", "run-2", {"search": {"status": "completed"}}, ("search",))
    assert builder.mark_judged_on(space, results, BOOK) == 1
    assert of(results, "search", "keys")["out_of_date_why"] == "the journey was walked again since"
    assert of(results, "menu", "keys")["out_of_date"] is False           # not walked again
    assert "out_of_date" not in builder.read_results(space)["journeys"]["search"]["results"]["keys"]
    # a newer walk of the result's own kind is saved
    second_pass(space, "run-3", {"search": {"status": "completed"}}, ("search",))
    results["journeys"]["search"]["results"]["colours:dark"] = {"walk": "dark", "run": "run-3"}
    assert builder.mark_judged_on(space, results, BOOK) == 1
    assert of(results, "search", "colours:dark")["judged_on"] == "the second pass"
    second_pass(space, "run-4", {"search": {"status": "completed"}}, ("search",))
    assert builder.mark_judged_on(space, results, BOOK) == 2
    assert of(results, "search", "colours:dark")["out_of_date_why"] == \
        "a newer walk of this kind is saved"
    # a walk of its own (by ear) is named as one
    scratch_walk(space, "by-ear", "run-5", {"menu": {"status": "completed"}}, ("menu",))
    results["journeys"]["menu"]["results"]["reader"] = {"walk": "by-ear", "run": "run-5"}
    assert builder.mark_judged_on(space, results, BOOK) == 2
    assert of(results, "menu", "reader")["judged_on"] == "the by-ear walk"
    # a journey no longer on the list does not count: it is left out, and not counted
    results["journeys"]["gone"] = {"results": {"keys": {"walk": "light", "run": "run-0"}}}
    assert builder.mark_judged_on(space, results, BOOK) == 2
    assert "gone" not in results["journeys"]
    # a run named by hand never reaches another folder; it is not the walk to judge
    results["journeys"]["menu"]["results"]["keys"]["run"] = "../run-1"
    assert builder.mark_judged_on(space, results, BOOK) == 3
    assert of(results, "menu", "keys")["judged_on"] == ""
    assert builder.out_of_date_line({}, "wikipedia") == ""
    assert builder.out_of_date_line(results, "wikipedia") == (
        "3 results were judged on an older walk: run `journey build wikipedia "
        "--with colours:dark,keys` again")


def test_the_dashboard_is_told_which_results_are_out_of_date(tmp_path: Path) -> None:
    """The dashboard knows no builder: whoever starts it hands it `mark_judged_on`."""
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    app_with_run(space.root)
    write_json(space.book, {"app": APP.id, "platform": "android", **BOOK})
    run_modules(space, "keys")
    scratch_walk(space, "light", "run-2", {"search": {"status": "completed"}}, ("search",))
    plain = app_state(Workspace(tmp_path), APP, Platform.ANDROID)["results"]
    assert plain["out_of_date"] is None
    assert "out_of_date" not in plain["journeys"]["search"]["results"]["keys"]
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(
        Workspace(tmp_path), judged_on=builder.mark_judged_on))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_port}/api/state?app=wikipedia&platform=android"
        with urllib.request.urlopen(url, timeout=5) as answer:
            shown = json.loads(answer.read())["results"]
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert shown["out_of_date"] == 1
    keys = shown["journeys"]["search"]["results"]["keys"]
    assert (keys["judged_on"], keys["out_of_date"]) == ("the light walk", True)


# ---- what a walk that did not get there, and a list that changed, leave behind -------------------
def test_a_walk_made_again_that_did_not_get_there_keeps_the_verdict_filed(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    second_pass(space, "run-2", {"search": {"status": "completed"}}, ("search",))
    first = of(run_modules(space, "colours:dark", journey_ids=("search",)), "search",
               "colours:dark")
    assert first["verdict"] != "not checked"

    def stopped(walk: str, ids: Any, plain: Any) -> dict[str, str]:
        return dict.fromkeys(ids, "the dark walk was stopped before this journey")

    again = run_modules(space, "colours:dark", model(), ("search",), walker=stopped,
                        rewalk=True)
    assert of(again, "search", "colours:dark") == first      # a real verdict is never lost
    # the walk was out of date, and making it again failed: the verdict is kept, and said
    # to be out of date, so the warning stands until a build gets there
    scratch_walk(space, "light", "run-3", {"search": {"status": "completed"}}, ("search",))
    again = run_modules(space, "colours:dark", model(), ("search",), walker=stopped)
    assert of(again, "search", "colours:dark")["verdict"] == first["verdict"]
    assert builder.mark_judged_on(space, again, BOOK) == 1


def test_a_second_pass_cut_off_halfway_is_made_again(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    second_pass(space, "run-2", {"search": {"status": "proposed"}}, ("search",))
    assert not current(space, "dark", BOOK["journeys"][0])   # the plan's limit came first
    second_pass(space, "run-3", {"search": {"status": "partial", "stopped_by": "interrupted"}},
                ("search",))
    assert not current(space, "dark", BOOK["journeys"][0])   # a person stopped it
    second_pass(space, "run-4", {"search": {"status": "completed"}}, ("search",))
    assert current(space, "dark", BOOK["journeys"][0])


def test_a_walk_made_again_that_ran_out_of_moves_is_not_made_on_every_build(
        tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)                        # the light walk: run-1
    journey = BOOK["journeys"][0]
    scratch_walk(space, "by-ear", "run-0", {"search": {"status": "completed"}}, ("search",))
    assert not current(space, "by-ear", journey)             # older than the light walk
    scratch_walk(space, "by-ear", "run-2", {"search": {"status": "partial",
                                                       "stopped_by": "out_of_moves"}},
                 ("search",))
    found = builder.material(space, "by-ear", journey)
    assert found is not None
    assert found.run == "run-2"                              # the newest attempt, not run-0
    assert current(space, "by-ear", journey)                 # so it is not walked again


def test_results_of_journeys_no_longer_completed_are_left_out_of_every_count(
        tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    app_with_run(space.root)
    write_json(space.book, {"app": APP.id, "platform": "android", **BOOK})
    assert main(["build", "wikipedia", "--with", "keys", "--no-walk"]) == 0
    rows = {r["id"]: r["status"] for r in builder.read_results(space)["scorecard"]["rows"]}
    assert rows["2.1.1"] == "fails"                          # the menu's button
    # the menu is walked again and ends partial: its results stay in the file, unused
    menu = {**BOOK["journeys"][1], "status": "partial"}
    write_json(space.book, {"app": APP.id, "platform": "android",
                            "journeys": [BOOK["journeys"][0], menu]})
    capsys.readouterr()
    assert main(["scorecard", "wikipedia", "--json"]) == 0
    card = json.loads(capsys.readouterr().out)
    assert {r["id"]: r["status"] for r in card["rows"]}["2.1.1"] == "no problem found"
    assert "menu" in builder.read_results(space)["journeys"]     # kept, not dropped
    shown = app_state(Workspace(tmp_path), APP, Platform.ANDROID,
                      judged_on=pipeline.judged_on)["results"]
    assert set(shown["journeys"]) == {"search"}
    assert {r["id"]: r["status"] for r in shown["scorecard"]["rows"]}["2.1.1"] == \
        "no problem found"
    assert main(["build", "wikipedia", "--with", "keys", "--no-walk"]) == 0
    assert "build: 1 journeys have results" in capsys.readouterr().out
    saved = {r["id"]: r["status"] for r in builder.read_results(space)["scorecard"]["rows"]}
    assert saved["2.1.1"] == "no problem found"


def test_a_build_whose_walk_gave_up_ends_with_1(tmp_path: Path, monkeypatch: Any,
                                                capsys: Any) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)

    def broken(request: Request) -> dict[str, Any]:
        raise LLMError("the model is not answering")

    results = pipeline.build(ctx, modules.picks("by-ear"), llm=FakeLLM(broken),
                             device=phone())
    assert "in a row" in results[pipeline.GAVE_UP]
    assert of(results, "search", "by-ear")["verdict"] == "not checked"
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    monkeypatch.setattr(pipeline, "build", lambda *a, **k: results)
    assert main(["build", "wikipedia", "--with", "by-ear"]) == 1
    assert "a walk gave up" in capsys.readouterr().err


def test_a_stop_asked_while_modules_judge_ends_the_judging(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    asked = iter([False, True])                              # asked once the first is judged
    said: list[str] = []
    results = run_modules(space, "keys", say=said.append, should_stop=lambda: next(asked))
    assert set(results["journeys"]) == {"search"}
    assert "stopped by a person (`journey stop`): 1 journeys not judged" in said


def test_an_older_walk_picked_in_place_of_a_result_s_is_not_called_newer() -> None:
    assert out_of_date("run-2", "run-3", "") == "a newer walk of this kind is saved"
    assert out_of_date("run-2", "run-1", "") == \
        "another walk of this kind is now the one to judge"


def test_an_unreadable_results_file_is_kept_aside_not_written_over(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    space.results.write_text("{ cut off half way")
    said: list[str] = []
    run_modules(space, "keys", say=said.append)
    assert (space.root / "results.json.bad").read_text() == "{ cut off half way"
    assert "results.json could not be read: kept as results.json.bad; starting afresh" in said
    assert builder.read_results(space)["journeys"]


def test_a_removed_or_signed_in_journey_named_to_a_build_is_refused(tmp_path: Path) -> None:
    listed = {"app": "wikipedia", "journeys": [
        {"id": "gone", "name": "Gone", "status": "removed"},
        {"id": "sync", "name": "Sync", "status": "out_of_scope", "needs_account": True}]}
    with pytest.raises(ConfigError, match="gone is not judged: it was removed"):
        builder.journeys_of(listed, ["gone"])
    with pytest.raises(ConfigError, match="sync is not judged: it needs a signed-in account"):
        builder.journeys_of(listed, ["sync"])


def test_a_journey_list_that_is_not_json_is_said_plainly(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    space.book.write_text("{ not json")
    with pytest.raises(ConfigError, match="is not valid JSON"):
        read_book(space)


def test_a_result_from_before_versions_is_given_the_version_it_was_kept_under(
        tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    run_modules(space, "words", journey_ids=("search",))
    results = builder.read_results(space)
    del results["journeys"]["search"]["results"]["words"]["version"]
    write_json(space.results, results)
    kept = run_modules(space, "words", model(), ("search",))
    # it is given the version it was kept under, so a later bump judges it again
    assert of(kept, "search", "words")["version"] == modules.find("words").version


def test_a_walk_on_another_build_than_the_one_it_follows_is_warned_about(
        tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    for run_id, build in (("old", "1.0"), ("new", "2.0"), ("unknown", "")):
        space.run(run_id).root.mkdir(parents=True)
        write_json(space.run(run_id).meta, {"run_id": run_id, "app_version": build})
    journeys = [{"id": "a", "run_id": "old"}, {"id": "b", "run_id": "old"},
                {"id": "c", "run_id": "new"}, {"id": "d", "run_id": "unknown"},
                {"id": "e", "run_id": "missing"}, {"id": "f", "run_id": ""}]
    said = pipeline.build_changed(space, journeys, "2.0")
    assert "build 2.0" in said
    assert "2 on 1.0" in said
    assert pipeline.build_changed(space, journeys[2:], "2.0") == ""
    assert pipeline.build_changed(space, journeys, "") == ""


def test_results_from_two_builds_of_the_app_are_called_out(tmp_path: Path) -> None:
    space = AppSpace(tmp_path)
    for run_id, build in (("old", "1.0"), ("new", "2.0")):
        space.run(run_id).root.mkdir(parents=True)
        write_json(space.run(run_id).meta, {"run_id": run_id, "app_version": build})
    assert builder.build_of_run(space, "light", "old") == "1.0"
    assert builder.build_of_run(space, "light", "../old") == ""
    results = {"journeys": {
        "a": {"results": {"words": {"build": "1.0"}, "colours": {"build": "2.0"}}},
        "b": {"results": {"words": {"build": "1.0"}}}}}
    said = builder.builds_line(results)
    assert "2 builds" in said
    assert "2 on 1.0" in said
    assert "1 on 2.0" in said
    del results["journeys"]["a"]["results"]["colours"]
    assert builder.builds_line(results) == ""


def test_a_real_verdict_is_kept_when_its_walk_is_gone_and_none_can_be_made(
        tmp_path: Path) -> None:
    space, run = app_with_run(tmp_path)
    run_modules(space, "reader")
    assert of(builder.read_results(space), "search", "reader")["verdict"] == "fails"
    shutil.rmtree(run.root)                                  # the walk folder is gone
    said: list[str] = []
    again = run_modules(space, "reader", say=said.append)    # and no phone to walk again
    assert of(again, "search", "reader")["verdict"] == "fails"
    assert any("its walk is not on disk" in line for line in said)


def test_a_saved_passes_reads_as_no_problem_found(tmp_path: Path) -> None:
    space, _ = app_with_run(tmp_path)
    write_json(space.results, {"journeys": {"search": {"name": "Search", "results": {
        "keys": {"module": "keys", "verdict": "passes", "findings": []}}}}})
    assert of(builder.read_results(space), "search", "keys")["verdict"] == "no problem found"
