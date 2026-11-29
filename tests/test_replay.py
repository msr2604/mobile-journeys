"""Walks that follow an earlier walk's moves, walks that start from a snapshot, and the
recipe the builder hands over."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from fakes import PNG, FakePhone, FakeScreen, el
from journey import doctor, modules, pipeline
from journey.builder import _direction, _submitted, _typed
from journey.catalog import Platform
from journey.cli import main
from journey.config import Settings, load_settings
from journey.device.android import _check_snapshot_name
from journey.errors import ConfigError
from journey.explore import Recorded, Replayer, Script, read_steps
from journey.explore.replay import REPLAYED, locate
from journey.explore.turn import TURN_SCHEMA, ActionType, JourneyState
from journey.llm import Request
from journey.module import Step, Walked
from journey.screen import Element, Observation
from journey.workspace import Workspace
from test_builder import APP, WIKI, of, phone, walker, workspace_with_a_walked_journey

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
    odd = Script((Recorded(home(), "Home", "wait"),), end=article())
    assert Replayer({"a": odd}).next("a", home()) is None
    scroll = Script((Recorded(home(), "Home", "scroll", direction="up"),
                     Recorded(home(), "Home", "back")), end=article())
    replayer = Replayer({"a": scroll})
    up, back = replayer.next("a", home()), replayer.next("a", home())
    assert up is not None
    assert back is not None
    assert (up.action.type, up.action.direction, back.action.type) == (
        ActionType.SCROLL, "up", ActionType.BACK)


# ---- recipes from a plain walk ------------------------------------------------------------------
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
    assert (_typed(old), _submitted(old)) == ("Jupiter", True)
    assert _typed({"kind": "type", "action": f'type "{"x" * 40}" in "Search"'}) == ""  # cut short
    assert _typed({"kind": "type", "text": "Mars", "action": 'type "Other" in "x"'}) == "Mars"
    assert _direction({"kind": "scroll", "action": "scroll up"}) == "up"
    assert _direction({"kind": "scroll", "direction": "down", "action": "scroll up"}) == "down"
    assert (_typed({"kind": "tap"}), _submitted({"kind": "tap"}), _direction({"kind": "tap"})) == (
        "", False, "")


# ---- walks made for modules ---------------------------------------------------------------------
def decisions(seen: list[Request]) -> list[Request]:
    """The moves of a journey the model was asked to decide."""
    return [r for r in seen if r.schema is TURN_SCHEMA and "Getting ready" not in r.prompt]


def test_a_walk_in_dark_mode_follows_the_plain_walk_without_asking_the_model(
        tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    seen: list[Request] = []
    device = phone()
    found = pipeline.build(ctx, modules.picks("colours:dark"), llm=walker(seen), device=device)
    assert of(found, "search", "colours:dark")["verdict"] == "passes"
    assert len(decisions(seen)) == 2                         # the plain walk's two; dark: none
    dark = ctx.space.walk("dark").latest_run()
    assert dark is not None
    steps = [s for s in read_steps(dark) if s["journey_id"]]
    assert [(s["action"], s["replayed"]) for s in steps] == [
        ('tap "Search"', True), ("journey completed", True)]
    assert steps[0]["cost_usd"] == 0.0                       # a replayed move asks no model
    # the second look runs beside the walk: its cost lands on whichever step is being
    # recorded when it comes back, or after the last one, so only the total is fixed
    late = json.loads(dark.meta.read_text())["extra"].get("late_cost_usd", 0)
    assert sum(s["cost_usd"] for s in steps) + late == pytest.approx(0.01)
    assert "taps: tapped" not in steps[0]["thinking"]
    assert steps[0]["thinking"] == REPLAYED
    assert json.loads(dark.meta.read_text())["extra"]["replayed_moves"] == 1
    checked = [r for r in seen if "check another agent's claim" in r.system]
    assert len(checked) == 2                                 # a replayed walk gets its second look
    assert ("night", "", "yes") in device.setting_log        # and the phone really was dark
    plain = ctx.space.walk("plain").latest_run()
    assert plain is not None
    assert not any(s["replayed"] for s in read_steps(plain)) # the plain walk is decided, always


def test_a_walk_by_ear_is_never_replayed(tmp_path: Path) -> None:
    """Finding the way by ear is the point of it."""
    ctx = workspace_with_a_walked_journey(tmp_path)
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=phone())   # a plain walk
    seen: list[Request] = []
    pipeline.build(ctx, modules.picks("by-ear"), llm=walker(seen), device=phone())
    assert len(decisions(seen)) == 2
    run = ctx.space.walk("by-ear").latest_run()
    assert run is not None
    assert not any(s["replayed"] for s in read_steps(run))


def test_where_the_model_takes_over_in_another_language_the_strict_guard_holds(
        tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    pipeline.build(ctx, modules.picks("keys"), llm=walker([]), device=phone())   # a plain walk
    changed = FakePhone([                                    # the home screen has a new banner
        FakeScreen("home", [el(0, "Rechercher", focusable=True, package=WIKI,
                               resource_id=f"{WIKI}:id/search"),
                            el(1, "Paramètres", focusable=True, package=WIKI,
                               resource_id=f"{WIKI}:id/settings"),
                            el(2, "Nouveau", package=WIKI, resource_id=f"{WIKI}:id/banner")],
                   showing=("MainActivity",), taps={"Paramètres": "settings"}, foreground=WIKI),
        FakeScreen("settings", [el(0, "Thème", package=WIKI)], foreground=WIKI),
    ], start="home", package=WIKI)
    seen: list[Request] = []
    pipeline.build(ctx, modules.picks("localization:fr"), llm=walker(seen, element=1),
                   device=changed)
    assert decisions(seen)                                   # the screen differed: it was asked
    settings = changed.screens["home"].elements[1].center
    assert f"tap {settings[0]},{settings[1]}" not in changed.inputs   # Settings was never tapped
    assert "settings" not in changed.visited                 # so its screen never showed
    assert any("only controls that the plain walk already pressed" in r.prompt for r in seen)
    assert changed.language == ""                            # the language was put back


# ---- snapshots -----------------------------------------------------------------------------------
def test_every_walk_starts_from_the_snapshot_that_is_set(tmp_path: Path) -> None:
    ctx = workspace_with_a_walked_journey(tmp_path)
    device = phone()
    pipeline.build(ctx, modules.picks("colours:dark"), llm=walker([]), device=device,
                   snapshot="clean")
    loads = [i for i, what in enumerate(device.inputs) if what == "load clean"]
    assert len(loads) == 2                                   # the plain walk, and the dark one
    assert device.inputs[loads[0] + 1] != "load clean"
    for kind in ("plain", "dark"):
        run = ctx.space.walk(kind).latest_run()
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
