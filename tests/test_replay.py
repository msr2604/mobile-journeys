"""Walks that follow an earlier walk's moves, walks that start from a snapshot, and the
recipe the builder hands over."""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from a11y_lens import modules
from a11y_lens.module import Step, Walked
from journey_core.errors import ConfigError
from journey_core.llm import Request
from journey_core.screen import Element, Observation
from journey_core.testing import PNG, el
from journey_core.workspace import Workspace
from journey_walker.device.conditions import LANGUAGE_TAG
from journey_walker.explore import Recorded, Replayer, Script, read_steps
from journey_walker.explore.replay import REPLAYED
from journey_walker.explore.turn import TURN_SCHEMA, ActionType, JourneyState

from journey import doctor, pipeline
from journey.builder.steps import direction, submitted, typed
from journey.catalog import Platform
from journey.cli import main
from journey.config import Settings, load_settings
from test_builder import APP, of, phone, walker, workspace_with_a_walked_journey

A = "com.example"


def screen(*elements: Element) -> Observation:
    return Observation(png=PNG, elements=elements, foreground=A, size=(1080, 2400))


def home(search: str = "Search", extra: str = "") -> Observation:
    items = [el(0, search, resource_id=f"{A}:id/search", bounds=(0, 200, 1080, 400)),
             el(1, "Settings", resource_id=f"{A}:id/settings", bounds=(0, 400, 1080, 600))]
    if extra:
        items.append(el(2, extra, resource_id=f"{A}:id/banner", bounds=(0, 600, 1080, 800)))
    return screen(*items)


def results(*titles: str) -> Observation:
    rows = [el(0, "", cls="android.view.ViewGroup", clickable=False,
               resource_id=f"{A}:id/results", bounds=(0, 200, 1080, 2000)),
            el(1, "", cls="android.widget.EditText", clickable=False, editable=True,
               resource_id=f"{A}:id/field", bounds=(0, 0, 1080, 180))]
    rows += [el(2 + i, title, cls="android.view.View", in_list=True,
                bounds=(0, 200 + 200 * i, 1080, 400 + 200 * i)) for i, title in enumerate(titles)]
    return screen(*rows)


def article(title: str = "Jupiter") -> Observation:
    return screen(el(0, title, clickable=False, resource_id=f"{A}:id/title"),
                  el(1, "Contents", resource_id=f"{A}:id/contents"))


RECIPE = Script(moves=(
    Recorded(home(), "Home", "tap", 0),
    Recorded(results("Jupiter", "Jupiter (god)"), "Search", "type", 1, text="Jupiter"),
    Recorded(results("Jupiter", "Jupiter (god)"), "Results", "tap", 3),
), end=article(), end_name="Article", outcome="the article is open")


# ---- the replayer -------------------------------------------------------------------------------
def test_a_walk_follows_the_recipe_while_the_screens_match() -> None:
    replayer = Replayer({"a": RECIPE})
    first = replayer.next("a", home())
    assert first is not None
    assert (first.action.type, first.action.element, first.thinking, first.state) == (
        ActionType.TAP, 0, REPLAYED, JourneyState.WORKING)
    typed = replayer.next("a", results("Jupiter", "Jupiter (god)"))
    assert typed is not None
    assert (typed.action.type, typed.action.element, typed.action.text) == (
        ActionType.TYPE, 1, "Jupiter")
    picked = replayer.next("a", results("Jupiter", "Jupiter (god)"))
    assert picked is not None
    assert picked.action.element == 3                        # the second row, as before
    done = replayer.next("a", article())
    assert done is not None
    assert (done.state, done.note, done.screen) == (
        JourneyState.COMPLETED, "the article is open", "Article")
    assert replayer.replayed == 3
    assert replayer.next("b", home()) is None                # no recipe: the model decides






def tip() -> Observation:
    return screen(el(0, "Got it", resource_id=f"{A}:id/tip_ok"),
                  el(1, "Swipe to see more", clickable=False, resource_id=f"{A}:id/tip_text"))


def switches(first: bool = False, second: bool = False) -> Observation:
    return screen(el(0, "Match system", resource_id=f"{A}:id/match", checkable=True,
                     checked=first, bounds=(0, 200, 1080, 400)),
                  el(1, "Dark", resource_id=f"{A}:id/dark", checkable=True, checked=second,
                     bounds=(0, 400, 1080, 600)),
                  el(2, "Help", resource_id=f"{A}:id/help", bounds=(0, 600, 1080, 800)))




def test_a_screen_with_one_more_control_is_still_the_same_screen() -> None:
    """A search box that shows its "clear" button this time: nearly all the same ids, so
    the same screen, as for the pictures kept of it. The recipe goes on."""
    def field(*extra: Element) -> Observation:
        ids = ("field", "voice", "back", "langs", "history", "title", "bar", "list")
        base = [el(i, "", cls="android.widget.EditText" if name == "field" else
                   "android.view.View", editable=name == "field", clickable=False,
                   resource_id=f"{A}:id/{name}", bounds=(0, 200 * i, 1080, 200 * i + 180))
                for i, name in enumerate(ids)]
        return screen(*base, *extra)

    recipe = Script((Recorded(field(), "Search", "type", 0, text="Jupiter"),),
                    end=article(), end_name="Article")
    clear = el(8, "Clear", resource_id=f"{A}:id/search_close_btn", bounds=(900, 0, 1080, 180))
    typed = Replayer({"a": recipe}).next("a", field(clear))
    assert typed is not None
    assert (typed.action.type, typed.action.element, typed.action.text) == (
        ActionType.TYPE, 0, "Jupiter")
    assert Replayer({"a": recipe}).next("a", home()) is None         # another screen is not




















# ---- recipes from a light walk ------------------------------------------------------------------
def walked(ended: str = "completed") -> Walked:
    return Walked("a", "A", ended=ended, outcome="the article is open", steps=(
        Step("Home", home(), kind="tap", target=0),
        Step("Home", home(), kind="tap", target=1, done=False),         # refused: not a move
        Step("Search", results("Jupiter"), kind="type", target=1, text="Jupiter", submit=True),
        Step("Article", article())))                                    # the walk's last look


def test_a_plain_walk_that_reached_the_end_is_a_recipe() -> None:
    recipe = pipeline.recipes({"a": walked()})["a"]
    assert [(m.name, m.kind, m.target, m.text, m.submit) for m in recipe.moves] == [
        ("Home", "tap", 0, "", False), ("Search", "type", 1, "Jupiter", True)]
    assert (recipe.end, recipe.end_name, recipe.outcome) == (
        article(), "Article", "the article is open")
    assert pipeline.recipes({"a": walked("blocked")}) == {}  # no route to follow
    assert pipeline.recipes({"a": Walked("a", "A", ended="completed")}) == {}


def test_an_older_run_says_what_it_typed_only_in_words() -> None:
    old = {"kind": "type", "action": 'type "Jupiter" in "Search Wikipedia" and search'}
    assert (typed(old), submitted(old)) == ("Jupiter", True)
    assert typed({"kind": "type", "action": f'type "{"x" * 40}" in "Search"'}) == ""  # cut short
    assert typed({"kind": "type", "text": "Mars", "action": 'type "Other" in "x"'}) == "Mars"
    assert direction({"kind": "scroll", "action": "scroll up"}) == "up"
    assert direction({"kind": "scroll", "direction": "down", "action": "scroll up"}) == "down"
    assert (typed({"kind": "tap"}), submitted({"kind": "tap"}), direction({"kind": "tap"})) == (
        "", False, "")


# ---- walks made for modules ---------------------------------------------------------------------
def decisions(seen: list[Request]) -> list[Request]:
    """The moves of a journey the model was asked to decide."""
    return [r for r in seen if r.schema is TURN_SCHEMA and "Getting ready" not in r.prompt]


def test_dark_mode_is_judged_from_pictures_with_no_move_decided_for_it(
        tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    seen: list[Request] = []
    device = phone()
    found = pipeline.build(ctx, modules.picks("colours:dark"), llm=walker(seen), device=device)
    assert of(found, "search", "colours:dark")["verdict"] == "no problem found"
    assert len(decisions(seen)) == 2                         # the walk's two moves, no more
    assert ctx.space.walk("dark").latest_run() is None       # there is no dark walk
    checked = [r for r in seen if "check another agent's claim" in r.system]
    assert len(checked) == 2                                 # the walk's, and the pass's
    assert ("night", "", "yes") in device.setting_log        # and the phone really was dark
    light = ctx.space.walk("light").latest_run()
    assert light is not None
    # the walk is decided, always (only the first-launch screens follow a recipe)
    assert not any(s["replayed"] for s in read_steps(light) if s["journey_id"])


def test_a_walk_by_ear_is_never_replayed(tmp_path: Path) -> None:
    """Finding the way by ear is the point of it."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=phone())   # a light walk
    seen: list[Request] = []
    pipeline.build(ctx, modules.picks("by-ear"), llm=walker(seen), device=phone())
    assert len(decisions(seen)) == 2
    run = ctx.space.walk("by-ear").latest_run()
    assert run is not None
    assert not any(s["replayed"] for s in read_steps(run) if s["journey_id"])


def test_every_walk_starts_from_the_snapshot_that_is_set(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("colours:dark"), llm=walker([]), device=device,
                   snapshot="clean")
    loads = [i for i, what in enumerate(device.inputs) if what == "load clean"]
    assert len(loads) == 2                                   # the walk, and the second pass
    assert device.inputs[loads[0] + 1] != "load clean"
    run = ctx.space.walk("light").latest_run()
    assert run is not None
    assert json.loads(run.meta.read_text())["snapshot"] == "clean"


def test_which_snapshot_is_used(tmp_path: Path) -> None:
    def ctx(app_own: str, setting: str) -> pipeline.Context:
        return pipeline.Context(Settings(home=tmp_path, snapshot=setting), Workspace(tmp_path),
                                replace(APP, snapshot=app_own), Platform.ANDROID)

    assert ctx("", "").snapshot() == ""                      # none: walks start where they are
    assert ctx("", "from-setting").snapshot() == "from-setting"
    assert ctx("app-own", "from-setting").snapshot() == "app-own"
    assert ctx("app-own", "from-setting").snapshot("named") == "named"
    assert load_settings({"JOURNEY_SNAPSHOT": "clean"}).snapshot == "clean"


def test_without_a_snapshot_nothing_is_loaded(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=device)
    assert not any(what.startswith("load") for what in device.inputs)


def test_saving_and_listing_snapshots(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    device = phone()
    monkeypatch.setattr(pipeline, "AndroidDevice", lambda serial="": device)
    assert main(["snapshot", "list"]) == 0
    assert "no snapshots yet" in capsys.readouterr().out
    assert main(["snapshot", "save"]) == 2                   # which name?
    assert main(["snapshot", "save", "clean"]) == 0
    assert "JOURNEY_SNAPSHOT=clean" in capsys.readouterr().out
    assert main(["snapshot", "list"]) == 0
    assert capsys.readouterr().out.strip() == "clean"
    assert device.inputs.count("close") == 3                 # the phone is let go each time




def test_the_doctor_says_when_no_snapshot_is_set(tmp_path: Path, monkeypatch: Any) -> None:
    none = doctor._snapshot(Settings(home=tmp_path))
    assert (none.ok, none.note) == (True, True)              # a note, not a fault
    assert "journey snapshot save NAME" in none.detail

    class Emulator:
        def __init__(self, **_: Any) -> None:
            pass

        def snapshots(self) -> list[str]:
            return ["clean"]

    monkeypatch.setattr(doctor, "AndroidDevice", Emulator)
    monkeypatch.setattr(doctor, "find_adb", lambda: "adb")
    there = doctor._snapshot(Settings(home=tmp_path, snapshot="clean"))
    assert (there.ok, there.note) == (True, False)
    gone = doctor._snapshot(Settings(home=tmp_path, snapshot="other"))
    assert not gone.ok
    assert "it has: clean" in gone.detail


def test_a_wrong_capture_or_language_is_refused_before_anything_is_spent(
        tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    """Not after research has run, a walk was made for it, or every journey was reset."""
    for wrong in ("language=french", "language=f", "drak"):
        with pytest.raises(ConfigError):
            pipeline.capture_names(wrong)
    assert pipeline.capture_names("language=pt-BR") == ("language=pt-BR",)
    with pytest.raises(ConfigError, match="not a value for localization"):
        modules.picks("localization:french")
    assert modules.LANGUAGE_VALUE.pattern == LANGUAGE_TAG.pattern    # one shape, said twice
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))

    def never(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("nothing starts with a wrong --capture")

    monkeypatch.setattr(pipeline, "check_phone", never)
    monkeypatch.setattr(pipeline, "research", never)
    assert main(["run", "wikipedia", "--capture", "drak"]) == 2
    assert "cannot capture 'drak'" in capsys.readouterr().err


def test_a_pass_that_follows_the_light_walk_does_not_find_out_its_theme_again(
        tmp_path: Path) -> None:
    """Some apps open on a screen that is dark in every theme, and a walk spends moves in
    the app's settings to find out that its theme is fine. The light walk measured it; the
    pass that follows it from the same start is not asked again."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=device)   # a light walk
    light = ctx.space.walk("light").latest_run()
    assert light is not None
    meta = json.loads(light.meta.read_text())
    meta["extra"]["theme"] = {"wanted": "light", "seen": "light", "switched": 0}
    light.meta.write_text(json.dumps(meta))
    seen: list[Request] = []
    pipeline.build(ctx, modules.picks("colours:dark"), llm=walker(seen), device=device)
    assert not [r for r in seen if "theme" in r.prompt.lower() and "Getting ready" in r.prompt]
    assert not [r for r in seen if "The journey you are walking" in r.prompt]   # all replayed


def test_a_walk_of_the_list_loads_its_snapshot_again_after_the_look_in_settings(
        tmp_path: Path) -> None:
    """The look in Settings and menus may flick a switch; the snapshot is loaded once more
    before the first journey is walked, and the phone is set to light mode again. Each
    journey after it, and the look around at the end, start from the snapshot too."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    nights: list[str] = []
    switch = device.set_night_mode

    def night(value: str) -> None:
        nights.append(value)
        switch(value)

    device.set_night_mode = night                            # type: ignore[method-assign]
    device.reader = SimpleNamespace(name="fake reader")      # type: ignore[attr-defined]
    pipeline.explore(ctx, rewalk=True, llm=walker([]), device=device, snapshot="clean",
                     reset="snapshot")
    loads = [i for i, what in enumerate(device.inputs) if what == "load clean"]
    # at the start, after the look, before the second journey, before the look around
    assert len(loads) == 4
    assert nights.count("no") >= 2                           # light mode set again after it
    run = ctx.space.latest_run()
    assert run is not None
    assert json.loads(run.meta.read_text())["extra"]["inventory"]["phone_put_back"] is True
