"""The screen-reader part: what is read out, what is wrong, and a journey walked by ear."""

import re
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from a11y_lens.screenreader import announce, audit
from a11y_lens.screenreader.view import MAX_STOPS
from journey_core.book import write_json
from journey_core.llm import Request
from journey_core.screen import Element, Observation
from journey_core.testing import PNG, FakeLLM, FakePhone, FakeScreen, el
from journey_core.workspace import Workspace
from journey_walker.device.android import uitree

from journey import pipeline
from journey.catalog import Platform, find_app
from journey.config import Settings
from walk_helpers import turn


def screen(*elements: Element, units: float | None = None) -> Observation:
    return Observation(png=PNG, elements=elements, foreground="com.example", size=(1080, 2400),
                       units_per_pixel=units)


XXHDPI = 160 / 480           # a phone at 480 dpi, as it reports itself: 3 pixels a point


HOME = screen(
    el(0, "", cls="android.widget.FrameLayout", clickable=False, bounds=(0, 0, 1080, 2400)),
    el(1, "Search Wikipedia", bounds=(40, 200, 1040, 340)),
    el(2, "", cls="android.widget.ImageButton", bounds=(900, 60, 1040, 190)),         # no name
    el(3, "Dark", cls="android.widget.RadioButton", checkable=True, checked=True,
       bounds=(40, 400, 1040, 540)),
    el(4, "Saved", cls="android.widget.LinearLayout", bounds=(40, 600, 1040, 740)),
    el(5, "Saved", cls="android.widget.TextView", clickable=False, bounds=(60, 640, 400, 700)),
    el(6, "Today's featured article", cls="android.widget.TextView", clickable=False,
       bounds=(40, 800, 1040, 880)),
)


















def listener(picks: list[int], seen: list[Request]) -> FakeLLM:
    answers = iter(picks)

    def answer(request: Request) -> dict[str, Any]:
        seen.append(request)
        return {"pick": next(answers), "sure": True, "trouble": ""}

    return FakeLLM(answer, cost_usd=0.01)








































# ---- measured against real TalkBack ----------------------------------------------------
# tests/data/talkback holds 20 screens of the Wikipedia Android app (org.wikipedia) on an
# API 37 emulator: NAME.xml is the screen's tree as journey reads it (the uncompressed
# dump, TalkBack off; trimmed to the app's windows and to attributes that are not at their
# default), NAME.talkback.txt is what TalkBack 17 said at each stop, in its order, stepping
# with swipes from the first item to the last ("left top right bottom<TAB>speech", "-" when
# its focus box was not seen). The test below holds the simulation to those recordings.

TALKBACK = Path(__file__).parent / "data" / "talkback"


def recorded(name: str) -> tuple[list[Element], list[tuple[tuple[int, ...] | None, str]]]:
    elements = uitree.parse((TALKBACK / f"{name}.xml").read_text(encoding="utf-8"))
    said = []
    for line in (TALKBACK / f"{name}.talkback.txt").read_text(encoding="utf-8").splitlines():
        box, speech = line.split("\t")
        said.append((None if box == "-" else tuple(int(v) for v in box.split()), speech))
    return elements, said


def _words(text: str) -> str:
    return " " + " ".join(re.sub(r"[^\w]+", " ", text.lower()).split()) + " "


def agreement(name: str) -> tuple[int, int, int, int]:
    """(TalkBack's stops, those the simulation has too, the simulation's extra stops, the
    found stops that are in the same order): a stop is the same when its name is among the
    words TalkBack said, or it sits where TalkBack's focus box was."""
    elements, said = recorded(name)
    stops = announce(elements)
    bounds = {e.index: e.bounds for e in elements}
    used: list[int] = []
    for box, speech in said:
        for at, stop in enumerate(stops):
            near = box is not None and all(abs(a - b) <= 8 for a, b in
                                           zip(box, bounds[stop.index], strict=True))
            named = stop.label and _words(stop.label) in _words(speech)
            if at not in used and (named or near):
                used.append(at)
                break
    in_order = sum(1 for a, b in pairwise(used) if a < b) + bool(used)
    return len(said), len(used), len(stops) - len(used), in_order


def test_the_simulated_reader_agrees_with_talkback_on_recorded_screens() -> None:
    names = sorted(p.name.removesuffix(".xml") for p in TALKBACK.glob("*.xml"))
    assert len(names) == 20
    totals = [sum(n) for n in zip(*(agreement(name) for name in names), strict=True)]
    talkback, found, extra, in_order = totals
    assert found / talkback >= 0.99            # 249 of 250 when this was written
    assert extra == 0
    assert in_order / found >= 0.99


def test_text_inside_a_control_with_its_own_name_is_not_a_stop() -> None:
    elements, _ = recorded("places_map")     # "EN" and "10" sit in "Filter language", "Show tabs"
    heard = [s.label for s in announce(elements)]
    assert {"Filter language", "Show tabs"} <= set(heard)
    assert not {"EN", "10"} & set(heard)


def test_a_focusable_part_of_a_row_is_its_own_stop_and_not_in_the_rows_name() -> None:
    elements, _ = recorded("languages")      # TalkBack: "1. English", then "EN"
    heard = [s.label for s in announce(elements)]
    assert heard[heard.index("1 English"):][:2] == ["1 English", "EN"]


def test_a_focusable_scroll_view_does_not_swallow_the_text_inside_it() -> None:
    elements, _ = recorded("theme_sheet")    # a ScrollView that is focusable but fits
    heard = [s.label for s in announce(elements)]
    assert heard[:2] == ["Reading", "140%"]


def test_a_compose_card_in_a_same_size_outer_box_is_one_stop() -> None:
    elements, _ = recorded("games")
    heard = [s.text for s in announce(elements)]
    assert "November 28 You're on question 4., button" in heard
    assert not any(text.startswith("unlabeled, button, disabled") for text in heard)


def test_a_control_floating_over_a_map_is_not_an_order_jump() -> None:
    elements, _ = recorded("places_map")     # the map, its attribution icon, then the top bar
    found = audit(screen(*elements)).findings
    assert [f for f in found if f.kind == "order_jump"] == []


def test_a_top_bar_read_after_the_content_is_still_an_order_jump() -> None:
    elements, said = recorded("feed_settings")      # TalkBack too reads "Go back" last
    assert said[-2][1] == "Go back. Button"
    found = audit(screen(*elements)).findings
    assert [f.kind for f in found if f.kind == "order_jump"] == ["order_jump"]


def test_the_front_window_keeps_track_of_which_control_reads_a_text() -> None:
    xml = ('<hierarchy><node package="other" class="X" bounds="[0,0][10,10]"/>'
           '<node package="app" class="android.widget.FrameLayout" clickable="true" '
           'content-desc="Show tabs" bounds="[0,0][100,100]">'
           '<node package="app" class="android.widget.TextView" text="10" '
           'bounds="[10,10][90,90]"/></node></hierarchy>')
    elements = uitree.in_front(uitree.parse(xml), "app")
    assert [(e.index, e.owner) for e in elements] == [(0, -1), (1, 0)]




PIXEL = 160 / 420            # 1080 pixels at 420 dpi: the emulator journey walks on








# ---- a long screen, read in parts -------------------------------------------------------------
def marker_map(count: int = 300, package: str = "com.example") -> list[Element]:
    """A map with `count` - 1 markers of one name, read before the one control that
    matters (item `count`)."""
    bg = el(0, "", cls="android.widget.FrameLayout", clickable=False, package=package,
            bounds=(0, 0, 1080, 2400))
    markers = [el(i, "Map Marker", cls="android.view.View", package=package,
                  bounds=(20 + 30 * (i % 30), 300 + 40 * (i // 30),
                          45 + 30 * (i % 30), 330 + 40 * (i // 30)))
               for i in range(1, count)]
    details = el(count, "Stop details", package=package, bounds=(100, 2000, 980, 2150))
    return [bg, *markers, details]




def test_by_ear_the_agent_reaches_an_item_past_the_first_part(tmp_path: Path) -> None:
    """Hundreds of markers come before the one control a journey needs: the agent reads on,
    with nothing pressed, until it hears it, and uses it."""
    app = find_app("wikipedia")
    own = app.android_package
    device = FakePhone([FakeScreen("map", marker_map(package=own), foreground=own,
                                   taps={"Stop details": "details"}),
                        FakeScreen("details", [el(0, "Arrivals", clickable=False, package=own)],
                                   foreground=own)], "map", package=own)
    device.reader = SimpleNamespace(name="fake reader")      # type: ignore[attr-defined]
    ctx = pipeline.Context(Settings(home=tmp_path, settle_seconds=0), Workspace(tmp_path),
                           app, Platform.ANDROID)
    ctx.space.root.mkdir(parents=True)
    write_json(ctx.space.book, {"app": app.id, "platform": "android", "journeys": [
        {"id": "stop", "name": "See a stop", "goal": "its arrivals", "steps": ["open it"],
         "importance": 0.9, "origin": "research", "status": "completed", "run_id": "r",
         "shots": [{"seq": 1, "file": "shots/0001.png", "screen": "Map", "action": "tap"}]}]})
    heard: list[str] = []

    def answer(request: Request) -> dict[str, Any]:
        if "check another agent's claim" in request.system:
            return {"verdict": "confirmed", "reason": "shown"}
        heard.append(request.prompt)
        if device.current == "details":
            return turn(state="completed", screen="Stop details")
        if "[300] Stop details" in request.prompt:
            return turn({"type": "tap", "element": 300}, screen="Map")
        return turn({"type": "wait", "text": "more"}, screen="Map")

    left = pipeline.walk_for_modules(ctx, "by-ear", ("stop",), llm=FakeLLM(answer),
                                     device=device)
    assert left == {}
    assert device.current == "details"
    assert all(p.count("\n[") <= MAX_STOPS for p in heard)  # never more than one part a move
    assert not any(i.startswith("swipe") for i in device.inputs)     # reading on moves nothing
