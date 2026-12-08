"""The second pass's pictures: what a switch of setting closes, and the screen after it."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

from journey_core.book import Book, BookStore, JourneyOp, Origin
from journey_core.screen import Observation
from journey_core.stopping import QuietWindow
from journey_core.testing import FakeClock, FakeLLM, FakePhone, FakeScreen, el
from journey_core.workspace import AppSpace
from journey_walker.explore import Explorer, Recorder, RunRecord, read_steps
from journey_walker.safety import Guard

from journey.catalog import Platform, find_app

APP = find_app("wikipedia")
PACKAGE = "com.example"
BG = el(9, "", cls="android.widget.FrameLayout", clickable=False, bounds=(0, 0, 1080, 2400))


def own(index: int, label: str, name: str) -> Any:
    return el(index, label, resource_id=f"{PACKAGE}:id/{name}")


def phone() -> FakePhone:
    """Two screens with a "More options" control each; each opens a menu on top."""
    return FakePhone([
        FakeScreen("home", [BG, own(0, "Search", "search"), own(1, "More options", "more"),
                            own(2, "Feed", "feed")],
                   taps={"Search": "list", "More options": "home menu"}),
        FakeScreen("home menu", [BG, own(0, "Settings", "settings"), own(1, "Help", "help")]),
        FakeScreen("list", [BG, own(0, "Sort", "sort"), own(1, "More options", "more"),
                            own(2, "Saved", "saved"), own(3, "Lists", "lists")],
                   taps={"More options": "list menu"}),
        FakeScreen("list menu", [BG, own(0, "Select", "select"), own(1, "Refresh", "refresh")]),
    ], start="home", package=PACKAGE)


class Switch:
    """A variant that closes a menu when the phone is switched, as Android redraws."""

    def __init__(self, name: str, device: FakePhone, shown_on: list[tuple[str, str]]) -> None:
        self.name = name
        self._device = device
        self._shown_on = shown_on

    @contextmanager
    def shown(self) -> Iterator[None]:
        device = self._device
        self._shown_on.append((self.name, device.current))
        if device.current.endswith("menu"):          # a menu does not survive a redraw
            device.history.pop()
            device.current = device.history[-1]
        yield


def turn(index: int = -1, state: str = "working", screen: str = "a screen") -> dict[str, Any]:
    action = {"type": "tap" if index >= 0 else "wait", "element": index, "x": -1, "y": -1,
              "text": "", "submit": False, "direction": ""}
    return {"screen": screen, "thinking": "because", "journey_state": state,
            "journey_note": "done" if state != "working" else "", "journey_ops": [],
            "action": action}


def walk(tmp_path: Path, device: FakePhone, script: list[dict[str, Any]],
         variants: tuple[Any, ...]) -> tuple[Book, AppSpace, RunRecord]:
    clock = FakeClock()
    answers = iter(script)
    llm = FakeLLM(lambda request: next(answers, turn(state="completed")), clock, seconds=1)
    space = AppSpace(tmp_path)
    book = BookStore(space, clock=clock.now).open(APP.id, "android")
    op = JourneyOp.parse({"op": "add", "name": "Use the menus", "importance": 0.9,
                          "steps": ["open", "do"]})
    assert op is not None
    book.apply(op, "research", Origin.RESEARCH)
    record = RunRecord(run_id="run-1", app=APP.id, platform="android", model="fake",
                       effort="high", prompt_version="t", device=device.serial)
    explorer = Explorer(llm=llm, device=device, guard=Guard(PACKAGE), book=book,
                        recorder=Recorder(space.run("run-1")), quiet=QuietWindow(120, clock),
                        app=APP, platform=Platform.ANDROID, record=record, clock=clock.now,
                        sleep=lambda seconds: None, setup_moves=0, background_checks=False,
                        variants=variants, fixed_list=True, max_free_moves=0)
    explorer.run()
    return book, space, record


def test_a_screen_gone_after_one_switch_is_not_photographed_under_the_others(
        tmp_path: Path) -> None:
    """Once a picture shows another screen, the menu has closed: the pictures after it
    would be of something else, and each switch costs seconds."""
    device, shown_on = phone(), []
    variants = tuple(Switch(n, device, shown_on) for n in ("dark", "large-text", "fr"))
    _, _, record = walk(tmp_path, device, [turn(2, screen="Home")], variants)
    on_menu = [name for name, screen in shown_on if screen == "home menu"]
    assert on_menu == ["dark"]
    captures = record.extra["captures"]
    assert captures["closed"] == 1
    assert captures["dark"]["lost"] == 1
    assert captures["large-text"]["lost"] == 0


def test_a_named_control_whose_menu_closed_is_not_photographed_again_on_another_screen(
        tmp_path: Path) -> None:
    """"More options" opened a menu on top of Home, and the switch closed it, back to
    Home. On the list, the same control opens a menu too: it is not switched for, so no
    switch closes it and no move is spent opening it again."""
    device, shown_on = phone(), []
    variants = (Switch("dark", device, shown_on),)
    script = [turn(2, screen="Home"),               # More options: the menu, which closes
              turn(1, screen="Home"),               # Search: the list
              turn(2, screen="List"),               # More options: the list's menu
              turn(state="completed", screen="List menu")]
    _, space, record = walk(tmp_path, device, script, variants)
    assert "list menu" in device.visited            # the menu opened, for the agent
    assert ("dark", "list menu") not in shown_on
    assert ("dark", "list") in shown_on             # other screens are still photographed
    assert record.extra["captures"]["closed"] == 1
    assert record.extra["captures"]["not_tried"] == 1
    steps = read_steps(space.run("run-1"))
    assert "photographed in other settings" not in str(steps[-1])


def test_an_unnamed_control_is_known_only_on_its_own_kind_of_screen(tmp_path: Path) -> None:
    """A control without a name is "element 1" on every screen: its words say nothing
    about what it opens elsewhere."""
    device, shown_on = phone(), []
    for screen in device.screens.values():
        screen.elements = [replace(e, text="") if e.text == "More options" else e
                           for e in screen.elements]
        screen.taps = {("" if k == "More options" else k): v for k, v in screen.taps.items()}
    variants = (Switch("dark", device, shown_on),)
    script = [turn(2, screen="Home"), turn(1, screen="Home"), turn(2, screen="List"),
              turn(state="completed", screen="List")]
    _, _, record = walk(tmp_path, device, script, variants)
    assert ("dark", "list menu") in shown_on        # tried, and closed again
    assert record.extra["captures"]["closed"] == 2


class Redrawing(FakePhone):
    """A phone whose app draws its screen again, over many glances, after a switch."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.drawing = 0

    def observe(self, screenshot: bool = True) -> Observation:
        obs = super().observe(screenshot)
        if self.drawing:
            self.drawing -= 1
            first = obs.elements[1]
            moved = replace(first, bounds=(first.bounds[0], first.bounds[1] + self.drawing,
                                           first.bounds[2], first.bounds[3] + self.drawing))
            return replace(obs, elements=(obs.elements[0], moved, *obs.elements[2:]))
        return obs


def test_after_the_pictures_the_next_move_waits_for_the_screen_to_be_drawn(
        tmp_path: Path) -> None:
    """Putting the phone back makes the app draw the screen again, and with a slow screen
    reader that takes longer than the usual wait. A tap aimed at it then misses: the
    next move is made only once it has come to rest."""
    base = phone()
    device = Redrawing(list(base.screens.values()), start="home", package=PACKAGE)

    class Back:
        name = "dark"

        @contextmanager
        def shown(self) -> Iterator[None]:
            yield
            device.drawing = 15                      # 15 glances of a screen being drawn

    _, space, _ = walk(tmp_path, device, [turn(state="completed", screen="Home")], (Back(),))
    first = read_steps(space.run("run-1"))[0]
    assert first["variants"]
    assert first["settled"] is True


def test_a_bar_that_closed_is_not_photographed_again_after_a_move_inside_it(
        tmp_path: Path) -> None:
    """A find bar stays open over several moves, and each one shows a new frame (a count
    of matches comes up). Once a switch has closed the bar, back to the article beneath,
    the bar on that article is not switched for again, whichever move came last."""
    page = [BG, *(own(i, f"Section {i}", f"section_{i}") for i in range(8))]
    toolbar = [own(8, "Find in article", "find"), own(9, "Save", "save")]
    bar = [own(10, "Find", "find_input"), own(11, "Next", "find_next"),
           own(12, "Close find", "find_close")]
    device, shown_on = FakePhone([                   # the bar takes the toolbar's place
        FakeScreen("article", [*page, *toolbar], taps={"Find in article": "find bar"}),
        FakeScreen("find bar", [*page, *bar], taps={"Next": "find bar 2"}),
        FakeScreen("find bar 2", [*page, *bar, own(13, "1/5", "find_count")]),
    ], start="article", package=PACKAGE), []

    class CloseBar:
        name = "dark"

        @contextmanager
        def shown(self) -> Iterator[None]:
            shown_on.append(device.current)
            if device.current.startswith("find bar"):
                device.current = "article"           # the bar does not survive a redraw
            yield

    script = [turn(9, screen="Article"),             # Find in article: the bar, which closes
              turn(9, screen="Article"),             # Find in article again
              turn(10, screen="Find bar"),           # Next: the bar, with a count
              turn(state="completed", screen="Find bar")]
    _, _, record = walk(tmp_path, device, script, (CloseBar(),))
    assert "find bar 2" in device.visited
    assert shown_on.count("find bar") == 1
    assert "find bar 2" not in shown_on
    assert record.extra["captures"]["closed"] == 1
