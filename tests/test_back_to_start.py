"""After a reset the app is put back as the walk found it, not only past its first-launch
screens: an app whose home was full at the start and is empty after its data was cleared
is brought back (by the model once, by its recipe after), and the journeys that could not
be are named. A dialog that shows only sometimes does not stop the recipe being followed
alone, and a journey that needs something saved first sets it up or stops as
"precondition"."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from a11y_lens.module import UNKNOWN, Walked
from a11y_lens.screenreader.module import BY_EAR
from journey_core.book import Journey, Origin, write_json
from journey_core.llm import Request
from journey_core.platform import ANDROID
from journey_core.screen import Observation
from journey_core.testing import ONBOARDED, FakeLLM, FakePhone, FakeScreen, el
from journey_core.workspace import Workspace
from journey_walker.explore import mover, prompts, read_steps
from journey_walker.explore.start_state import differs

from journey import pipeline
from journey.catalog import Platform
from journey.config import Settings
from test_explorer import tap, turn
from test_fresh_start import APP, BG, OWN, WALKING, button

BACK = "not as it was at the start of the walk"      # what the put-back step is told
MARKERS = [el(20 + i, "Stop", cls="android.view.View", package=OWN,
              bounds=(100 + 80 * i, 800, 160 + 80 * i, 860)) for i in range(8)]


@pytest.fixture(autouse=True)
def no_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mover, "REPLAY_PACE_S", 0.0)


def home(*more: Any) -> list[Any]:
    return [BG, button(0, "Language"), button(1, "Search"), button(2, "Locate"), *more]


class EmptyAfterClear(FakePhone):
    """An app whose home shows stops on a map only once it knows where the phone is
    (its own setting "located"); clearing its data forgets that. `news_on`: the clears
    after which a "What's new" dialog, drawn without any id, shows before the region."""

    def __init__(self, news_on: tuple[int, ...] = (1,), locate_works: bool = True) -> None:
        located = {"Locate": ("located", "yes")} if locate_works else {}
        super().__init__([
            FakeScreen("home", home(*MARKERS), taps={"Search": "search", "Locate": "home"},
                       sets=located, foreground=OWN),
            FakeScreen("empty", home(), taps={"Locate": "home"} if locate_works else {},
                       sets=located, foreground=OWN),
            FakeScreen("search", [BG, button(0, "Query")], foreground=OWN),
            FakeScreen("welcome", [BG, button(0, "Continue")], taps={"Continue": "region"},
                       sets={"Continue": (ONBOARDED, "yes")}, foreground=OWN),
            FakeScreen("news", [
                el(0, "", cls="android.widget.FrameLayout", clickable=False, package=OWN,
                   resource_id="android:id/content", bounds=(120, 500, 960, 1800)),
                el(1, "What's new", cls="android.widget.TextView", clickable=False,
                   package=OWN, bounds=(180, 600, 900, 700)),
                el(2, "", cls="android.view.View", package=OWN, child_text=["Close"],
                   bounds=(700, 1600, 900, 1750))], foreground=OWN),
            FakeScreen("region", [BG, button(0, "Seattle")], taps={"Seattle": "home"},
                       sets={"Seattle": ("region", "seattle")}, foreground=OWN),
        ], start="home", package=OWN, onboarding="welcome")
        self.news_on = news_on
        self.clears = 0
        self.reader = SimpleNamespace(name="fake reader")

    def clear_app_data(self, package: str, grant: tuple[str, ...] = ()) -> None:
        super().clear_app_data(package, grant)
        self.clears += 1
        self.screens["welcome"].taps["Continue"] = \
            "news" if self.clears in self.news_on else "region"

    def tap(self, x: int, y: int) -> None:          # the dialog's button: its label is a child's
        if self.current == "news":
            self.inputs.append(f"tap {x},{y}")
            if 700 <= x <= 900 and 1600 <= y <= 1750:
                self._go("region")
            return
        super().tap(x, y)

    def _first_screen(self) -> str:
        first = super()._first_screen()
        return "empty" if first == "home" and "located" not in self.prefs else first


def context(tmp_path: Path, journeys: list[dict[str, Any]] | None = None,
            status: str = "proposed") -> pipeline.Context:
    ctx = pipeline.Context(Settings(home=tmp_path, quiet_seconds=1, max_free_moves=0,
                                    settle_seconds=0),
                           Workspace(tmp_path), APP, Platform.ANDROID)
    ctx.space.root.mkdir(parents=True)
    done = {"shots": [{"seq": 1, "file": "shots/0001.png", "screen": "Home",
                       "action": "tap"}], "run_id": "run-1", "outcome": "shown"} \
        if status == "completed" else {}
    write_json(ctx.space.book, {
        "app": APP.id, "platform": "android", "phase": "", "phase_detail": "",
        "journeys": journeys or [
            {"id": f"j{n}", "name": f"Journey {n}", "goal": "see the stops",
             "steps": ["look"], "importance": 0.9 - n / 10, "origin": "research",
             "status": status, **done} for n in (1, 2, 3)]})
    return ctx



def press(device: FakePhone, label: str) -> dict[str, Any]:
    """A tap on the control of the screen in front that reads `label`."""
    elements = device.screens[device.current].elements
    return tap(next(i for i, e in enumerate(elements) if e.label == label))


def model(device: FakePhone, asked: list[str], starts: list[str],
          can_put_back: bool = True) -> FakeLLM:
    """Gets past the first-launch screens by their one button, puts the app back with
    "Locate" when told it differs, and completes each journey at once, noting the screen
    it started on."""

    def answer(request: Request) -> dict[str, Any]:
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "shown"}
        if WALKING in request.prompt:
            if "(just started)" in request.prompt:            # its first move
                starts.append(device.current)
            return turn(state="completed", screen=device.current)
        asked.append(device.current)
        if BACK in request.prompt:
            if not can_put_back:
                return turn(state="not_available", screen=device.current)
            if device.current == "empty":
                return turn(press(device, "Locate"), screen="Home, no stops")
            return turn(state="completed", screen="Home")
        if device.current == "welcome":
            return turn(press(device, "Continue"), screen="welcome")
        if device.current == "news":
            return turn(tap(2), screen="news")
        if device.current == "region":
            return turn(press(device, "Seattle"), screen="region")
        return turn(state="completed", screen="Home")

    return FakeLLM(answer)


def walk(tmp_path: Path, device: EmptyAfterClear, can_put_back: bool = True
         ) -> tuple[pipeline.Context, list[str], list[str]]:
    ctx, asked, starts = context(tmp_path), [], []
    device.prefs = {ONBOARDED: "yes", "region": "seattle", "located": "yes"}
    device.save_snapshot("clean")
    pipeline.explore(ctx, rewalk=True, llm=model(device, asked, starts, can_put_back),
                     device=device, snapshot="clean")
    return ctx, asked, starts


def extra(ctx: pipeline.Context) -> dict[str, Any]:
    run = ctx.space.latest_run()
    assert run is not None
    found: dict[str, Any] = json.loads(run.meta.read_text())["extra"]
    return found


def test_the_check_tells_an_emptied_map_from_the_same_one() -> None:
    def look(*elements: Any) -> Observation:
        return Observation(png=b"", elements=tuple(elements), foreground=OWN,
                           size=(1080, 2400))

    full, empty = look(*home(*MARKERS)), look(*home())
    assert "8 View \"Stop\" items then, 0 now" in differs(full, empty, ANDROID)
    assert differs(full, full, ANDROID) == ""
    assert differs(empty, full, ANDROID) == ""                # fuller is never a difference
    assert differs(full, look(*home(*MARKERS[:5])), ANDROID) == ""     # drifting a little
    other = look(BG, button(0, "Query"), button(1, "Filters"))
    assert "another screen" in differs(full, other, ANDROID)


def test_an_app_that_opens_empty_after_a_clear_is_put_back_then_by_its_recipe(
        tmp_path: Path) -> None:
    device = EmptyAfterClear()
    ctx, asked, starts = walk(tmp_path, device)
    assert device.clears == 3                                 # after the look, before j2, j3
    assert starts == ["home", "home", "home"]                 # every journey from a full map
    assert asked.count("empty") == 1                          # the model once; then the recipe
    state = extra(ctx)["start_state"]
    assert state["differed"] == 3
    assert state["put_back"] == 3
    assert "journeys" not in state
    back = extra(ctx)["onboarding"]["back_to_start"]
    assert (back["moves"], back["by_model"], back["by_recipe"]) == (1, 1, 2)
    run = ctx.space.latest_run()
    assert run is not None
    firsts = {s["journey_id"]: s for s in reversed(read_steps(run)) if s["journey_id"]}
    assert all(s["fresh_start"] and s["reopened"] for s in firsts.values())


def test_the_onboarding_recipe_is_followed_alone_when_a_dialog_shows_only_sometimes(
        tmp_path: Path) -> None:
    """A "What's new" dialog drawn with no id at all, after the first and third clear but
    not the second: its move is an optional step of the recipe, found by its screen."""
    device = EmptyAfterClear(news_on=(1, 3))
    ctx, asked, _ = walk(tmp_path, device)
    assert asked.count("news") == 1                           # the model, the first time only
    assert asked.count("welcome") == 1
    onboarding = extra(ctx)["onboarding"]
    assert onboarding["moves"] == 3                           # welcome, news, region
    # the model: at the walk's start (nothing to do, the snapshot is past them) and after
    # the first clear; the recipe alone after the other two
    assert (onboarding["by_model"], onboarding["by_recipe"]) == (2, 2)


def test_a_dialog_first_seen_later_joins_the_recipe_and_the_rest_is_kept(
        tmp_path: Path) -> None:
    device = EmptyAfterClear(news_on=(2,))
    ctx, asked, _ = walk(tmp_path, device)
    assert asked.count("news") == 1                           # the model, where it is new
    assert asked.count("welcome") == 1                        # ...the recipe elsewhere
    onboarding = extra(ctx)["onboarding"]
    assert onboarding["moves"] == 3
    assert onboarding["by_recipe"] >= 1                       # the third reset, alone


def test_when_the_app_cannot_be_put_back_the_journeys_say_so(tmp_path: Path) -> None:
    device = EmptyAfterClear(locate_works=False)
    ctx, asked, starts = walk(tmp_path, device, can_put_back=False)
    assert starts == ["empty", "empty", "empty"]              # each after a clear
    assert asked.count("empty") == 1                          # asked once, not each reset
    state = extra(ctx)["start_state"]
    assert state["put_back"] == 0
    assert set(state["journeys"]) == {"j1", "j2", "j3"}
    assert "Stop" in state["note"]
    assert "back_to_start" not in extra(ctx)["onboarding"]


def test_a_journey_that_needs_something_saved_first_is_told_to_set_it_up() -> None:
    prompt = prompts.system(ANDROID)
    assert "make it true first" in prompt
    assert "stopped_by precondition" in prompt
    focus = Journey(id="remove", name="Remove a starred stop", goal="unstar it",
                    steps=("open Starred", "remove it"), importance=0.5,
                    origin=Origin.RESEARCH, needs_first="At least one stop is starred")
    _, turn_prompt = prompts.turn_parts(APP, Platform.ANDROID, Observation(
        png=b"", elements=(), foreground=OWN, size=(1080, 2400)), [focus], focus, 0, 30,
        [], [])
    assert "Needed first: At least one stop is starred (after the reset, make it true " \
        "first" in turn_prompt


def test_a_journey_that_needs_a_starred_item_sets_it_up_or_stops_as_precondition(
        tmp_path: Path) -> None:
    """The cleared app has nothing starred. One walk stars an item first and goes on; the
    other cannot, and stops as "precondition" with what was missing."""
    device = EmptyAfterClear()
    device.screens["search"] = FakeScreen("search", [BG, button(0, "Star")],
                                          sets={"Star": ("starred", "yes")}, foreground=OWN)
    needs = {"steps": ["open the starred list", "remove one"], "importance": 0.8,
             "origin": "research", "status": "proposed",
             "needs_first": "At least one stop is starred"}
    ctx = context(tmp_path, [{"id": "remove", "name": "Remove a starred stop",
                              "goal": "unstar a stop", **needs},
                             {"id": "remove-route", "name": "Remove a starred route",
                              "goal": "unstar a route", **needs, "importance": 0.7}])
    device.prefs = {ONBOARDED: "yes", "region": "seattle", "located": "yes"}
    device.save_snapshot("clean")

    def answer(request: Request) -> dict[str, Any]:
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "shown"}
        if WALKING not in request.prompt:
            return model(device, [], []).ask(request).data
        if "[remove-route]" in request.prompt:               # no route can be starred here
            return {**turn(state="stopped", screen=device.current),
                    "stopped_by": "precondition",
                    "stop_note": "nothing is starred after the reset and no route can be "
                                 "starred signed out"}
        if "starred" not in device.prefs:                    # the setup step first
            return turn(press(device, "Search" if device.current != "search" else "Star"),
                        screen=device.current)
        return turn(state="completed", screen=device.current)

    pipeline.explore(ctx, rewalk=True, llm=FakeLLM(answer), device=device, snapshot="clean")
    book = {j["id"]: j for j in json.loads(ctx.space.book.read_text())["journeys"]}
    assert book["remove"]["status"] == "completed"
    assert book["remove-route"]["stopped_by"] == "precondition"
    assert "no route can be starred" in book["remove-route"]["stop_note"]


def test_a_walk_by_ear_stopped_by_a_precondition_says_what_was_missing() -> None:
    walked = Walked(id="remove", name="Remove a starred stop", ended="partial",
                    stopped_by="precondition",
                    outcome="The Starred stops list was empty after the reset.")
    result = BY_EAR.judge(None, walked)                       # type: ignore[arg-type, misc]
    assert result.verdict == UNKNOWN
    assert "needs something first" in result.summary
    assert "Starred stops list was empty" in result.summary
