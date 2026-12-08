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
from journey_walker.device.android.device import _check_snapshot_name
from journey_walker.device.conditions import LANGUAGE_TAG
from journey_walker.explore import Recorded, Replayer, Script, read_steps
from journey_walker.explore.replay import REPLAYED, locate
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


def test_the_words_on_the_screen_do_not_matter_only_what_the_controls_are() -> None:
    replayer = Replayer({"a": RECIPE})
    first = replayer.next("a", home(search="Rechercher"))    # the app in French
    assert first is not None
    assert first.action.element == 0
    replayer.next("a", results("Saturne", "Saturne (dieu)", "Saturne (fusée)"))
    row = replayer.next("a", results("Saturne", "Saturne (dieu)", "Saturne (fusée)"))
    assert row is not None
    assert row.action.element == 3                           # still the second row of the list
    short = Recorded(results("Jupiter", "Jupiter (god)"), "Results", "tap", 3)
    assert locate(short, results("Only one")) == -1          # there is no second row now


def test_where_the_screen_differs_the_model_decides_and_the_replay_picks_up_after() -> None:
    replayer = Replayer({"a": RECIPE})
    assert replayer.next("a", home(extra="What's new")) is None      # another kind of screen
    assert replayer.replayed == 0
    # the model dismissed the banner: the recipe's first move fits again
    assert replayer.next("a", home()) is not None
    # now the app shows something the recipe does not know, and the model types itself,
    # which is what the recipe's next move does: the replay goes on with the move after it
    assert replayer.next("a", article("An advert")) is None
    after = replayer.next("a", results("Jupiter", "Jupiter (god)"))
    assert after is not None
    assert after.action.type is ActionType.TYPE              # the recipe's own next move
    # the end must look like the earlier walk's end, or the model is asked
    replayer.next("a", results("Jupiter", "Jupiter (god)"))
    assert replayer.next("a", home()) is None


def tip() -> Observation:
    return screen(el(0, "Got it", resource_id=f"{A}:id/tip_ok"),
                  el(1, "Swipe to see more", clickable=False, resource_id=f"{A}:id/tip_text"))


def switches(first: bool = False, second: bool = False) -> Observation:
    return screen(el(0, "Match system", resource_id=f"{A}:id/match", checkable=True,
                     checked=first, bounds=(0, 200, 1080, 400)),
                  el(1, "Dark", resource_id=f"{A}:id/dark", checkable=True, checked=second,
                     bounds=(0, 400, 1080, 600)),
                  el(2, "Help", resource_id=f"{A}:id/help", bounds=(0, 600, 1080, 800)))


def test_a_move_that_is_not_needed_this_time_is_skipped_not_left_to_the_model() -> None:
    """The earlier walk dismissed a tip that is shown once. This time the app opens on the
    screen after it: the recipe goes on from there, and the model is asked only how the
    journey ended (not every move was made)."""
    recipe = Script((Recorded(tip(), "Tip", "tap", 0), *RECIPE.moves), end=article(),
                    end_name="Article", outcome="the article is open")
    replayer = Replayer({"a": recipe})
    first = replayer.next("a", home())                       # no tip: straight to Home
    assert first is not None
    assert (first.action.type, first.action.element) == (ActionType.TAP, 0)
    for obs in (results("Jupiter", "Jupiter (god)"), results("Jupiter", "Jupiter (god)")):
        assert replayer.next("a", obs) is not None           # and on along the recipe
    assert replayer.replayed == 3
    assert replayer.next("a", article()) is None             # the end is the model's to say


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


def test_a_row_is_found_again_on_a_screen_that_differs_by_one_control() -> None:
    """A row with no id is named by its list and its screen's frame. On the same screen
    with one control more (so: another frame, to the id), it is still that list's row."""
    def found(*extra: Element) -> Observation:
        ids = ("back", "voice", "langs", "title", "bar", "tabs", "hint")
        base = [el(10 + i, "", clickable=False, resource_id=f"{A}:id/{name}",
                   bounds=(0, 0, 10, 10)) for i, name in enumerate(ids)]
        return screen(*results("Jupiter", "Jupiter (god)").elements, *base, *extra)

    move = Recorded(found(), "Results", "tap", 3)
    clear = el(30, "Clear", resource_id=f"{A}:id/search_close_btn", bounds=(900, 0, 1080, 180))
    assert locate(move, found(clear)) == 3


def test_a_move_that_did_not_hold_is_not_skipped_past() -> None:
    """A menu closed again and the app is back where the last move was made. The moves
    inside the menu are not jumped over to a later move on this screen: the model decides."""
    menu = screen(el(0, "Refresh", resource_id=f"{A}:id/refresh"),
                  el(1, "About", resource_id=f"{A}:id/about"))
    recipe = Script((Recorded(home(), "Home", "tap", 1), Recorded(menu, "Menu", "tap", 0),
                     Recorded(home(), "Home", "tap", 0)), end=article())
    replayer = Replayer({"a": recipe})
    assert replayer.next("a", home()) is not None            # open the menu
    assert replayer.next("a", home()) is None                # it closed: the model's move
    reopened = replayer.next("a", menu)                      # the model opened it again
    assert reopened is not None
    assert reopened.action.element == 0                      # the recipe's move in the menu


def test_a_replayed_move_that_missed_has_not_been_made() -> None:
    """The guard refused it, or the screen changed under it. It stays the move in hand:
    the next recorded move is not made in its place."""
    recipe = Script((Recorded(switches(), "Theme", "tap", 0),
                     Recorded(switches(first=True), "Theme", "tap", 1)),
                    end=switches(first=True, second=True))
    replayer = Replayer({"a": recipe})
    assert replayer.next("a", switches()) is not None
    replayer.missed("a")
    assert replayer.replayed == 0                            # it never reached the phone
    assert replayer.next("a", switches()) is None            # the model's move
    # the model closed a tip that had come up; the switch is still off: the move is made
    replayer._handed["a"] = tip().elements
    again = replayer.next("a", switches())
    assert again is not None
    assert again.action.element == 0                         # "Match system", not "Dark"


def test_a_move_the_model_has_just_made_itself_is_not_made_twice() -> None:
    """After a miss the model often makes the same move itself. On a screen that stays
    the same, the control says whether it did: a switch that is now on is not pressed
    again (that would switch it off). Where the control does not show it, the model goes
    on deciding."""
    recipe = Script((Recorded(switches(), "Theme", "tap", 0),
                     Recorded(switches(first=True), "Theme", "tap", 1)),
                    end=switches(first=True, second=True))
    replayer = Replayer({"a": recipe})
    replayer.next("a", switches())
    replayer.missed("a")
    assert replayer.next("a", switches()) is None            # the model switches it on itself
    after = replayer.next("a", switches(first=True))
    assert after is not None
    assert after.action.element == 1                         # on to "Dark": not "Match" again
    plain = Script((Recorded(switches(), "Theme", "tap", 2),
                    Recorded(switches(), "Theme", "tap", 1)), end=switches(second=True))
    unsure = Replayer({"a": plain})
    unsure.next("a", switches())
    unsure.missed("a")
    assert unsure.next("a", switches()) is None              # the model's move
    assert unsure.next("a", switches()) is None              # "Help" shows nothing: not twice


def test_a_row_of_a_list_is_the_same_row_only_where_it_sat() -> None:
    """A row with no id is "the second row" and nothing more. When the list came to rest
    half a screen further on, the second row there is another row: the model decides."""
    move = Recorded(results("Jupiter", "Jupiter (god)"), "Results", "tap", 3)
    assert locate(move, results("Jupiter", "Jupiter (god)")) == 3
    shifted = results("Jupiter", "Jupiter (god)")
    for row in shifted.elements[2:]:
        row.bounds = (0, row.bounds[1] + 150, 1080, row.bounds[3] + 150)
    assert locate(move, shifted) == -1


def test_a_replayed_move_that_missed_hands_the_next_one_to_the_model() -> None:
    replayer = Replayer({"a": RECIPE})
    assert replayer.next("a", home()) is not None
    replayer.missed("a")                                     # the guard refused it, say
    assert replayer.next("a", results("Jupiter", "Jupiter (god)")) is None
    assert replayer.next("a", results("Jupiter", "Jupiter (god)")) is not None


def test_once_the_model_stepped_in_the_replayer_never_says_the_journey_is_done() -> None:
    """A screen of the right kind is not proof: only a recipe that ran clean ends a walk."""
    save = Script((Recorded(article(), "Article", "tap", 1),), end=article(),
                  end_name="Article", outcome="the article is saved")
    missed = Replayer({"a": save})
    assert missed.next("a", article()) is not None           # the tap is handed out
    missed.missed("a")                                       # ...and refused
    assert missed.next("a", article()) is None               # the model's move
    assert missed.next("a", article()) is None               # the end is the model's to say
    stepped = Replayer({"a": RECIPE})
    assert stepped.next("a", home(extra="What's new")) is None       # the model steps in once
    for obs in (home(), results("Jupiter", "Jupiter (god)"), results("Jupiter", "Jupiter (god)")):
        assert stepped.next("a", obs) is not None            # the recipe goes on
    assert stepped.next("a", article()) is None              # but it does not call it done
    clean = Replayer({"a": save})
    clean.next("a", article())
    done = clean.next("a", article())
    assert done is not None
    assert done.state is JourneyState.COMPLETED


def test_a_journey_walked_again_starts_its_recipe_from_the_top() -> None:
    replayer = Replayer({"a": RECIPE})
    replayer.next("a", home())
    replayer.missed("a")
    replayer.begin("a")                                      # the same journey, a new walk
    first = replayer.next("a", home())
    assert first is not None
    assert first.action.element == 0


def test_a_move_that_cannot_be_made_again_as_it_was_is_left_to_the_model() -> None:
    no_text = Script((Recorded(results("x"), "Search", "type", 1),), end=article())
    assert Replayer({"a": no_text}).next("a", results("x")) is None
    odd = Script((Recorded(home(), "Home", "swim"),), end=article())    # no such move
    assert Replayer({"a": odd}).next("a", home()) is None
    waited = Script((Recorded(home(), "Home", "wait"), Recorded(home(), "Home", "restart")),
                    end=article())
    again = Replayer({"a": waited})
    first, second = again.next("a", home()), again.next("a", home())
    assert first is not None
    assert second is not None                                # made again as they were
    assert (first.action.type, second.action.type) == (ActionType.WAIT, ActionType.RESTART)
    scroll = Script((Recorded(home(), "Home", "scroll", direction="up"),
                     Recorded(home(), "Home", "back")), end=article())
    replayer = Replayer({"a": scroll})
    up, back = replayer.next("a", home()), replayer.next("a", home())
    assert up is not None
    assert back is not None
    assert (up.action.type, up.action.direction, back.action.type) == (
        ActionType.SCROLL, "up", ActionType.BACK)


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
    assert of(found, "search", "colours:dark")["verdict"] == "passes"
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


def test_a_snapshot_name_is_plain_before_it_reaches_the_emulator() -> None:
    _check_snapshot_name("journey-clean_1.0")
    for bad in ("", "two words", "a;b", "-leading"):
        with pytest.raises(ConfigError, match="not a snapshot name"):
            _check_snapshot_name(bad)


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
