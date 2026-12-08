"""Stage 3: the explorer walking journeys on a fake phone with a scripted model."""

from pathlib import Path
from typing import Any

from journey_core.book import Book, BookStore, JourneyOp, Origin
from journey_core.llm import Request
from journey_core.platform import ANDROID
from journey_core.screen import Observation
from journey_core.stopping import QuietWindow
from journey_core.testing import PNG, FakeClock, FakeLLM, FakePhone, FakeScreen, el
from journey_core.workspace import AppSpace
from journey_walker.explore import (
    Explorer,
    Recorder,
    RunRecord,
    Verifier,
    prompts,
)
from journey_walker.explore.prompts import system
from journey_walker.safety import Guard

from journey.catalog import Platform, find_app

APP = find_app("wikipedia")
PACKAGE = "com.example"
SYSTEM = system(ANDROID)             # what the agent is told, on Android
BG = el(9, "", cls="android.widget.FrameLayout", clickable=False, bounds=(0, 0, 1080, 2400))


def phone() -> FakePhone:
    return FakePhone([
        FakeScreen("home", [BG, el(0, "Search"), el(1, "Donate"), el(2, "Settings")],
                   showing=("MainActivity", "HomeFragment"),
                   taps={"Search": "search", "Settings": "settings"}),
        FakeScreen("search", [BG, el(0, "Marie Curie")], showing=("SearchActivity",),
                   taps={"Marie Curie": "article"}),
        FakeScreen("article", [BG, el(0, "Save")], showing=("PageActivity", "PageFragment")),
        FakeScreen("settings", [BG, el(0, "Theme")], showing=("SettingsActivity",)),
    ], start="home", package=PACKAGE)


def turn(action: dict[str, Any] | None = None, state: str = "working", ops: list[Any] | None = None,
         screen: str = "a screen", note: str = "") -> dict[str, Any]:
    base = {"type": "wait", "element": -1, "x": -1, "y": -1, "text": "", "submit": False,
            "direction": ""}
    return {"screen": screen, "thinking": "because", "journey_state": state,
            "journey_note": note, "journey_ops": ops or [], "action": {**base, **(action or {})}}


def tap(index: int) -> dict[str, Any]:
    return {"type": "tap", "element": index}


def add_op(name: str) -> dict[str, Any]:
    return {"op": "add", "id": "", "name": name, "goal": "g", "steps": ["s"],
            "importance": 0.4, "needs_account": False, "reason": "seen in the app", "sources": []}


def setup(tmp_path: Path, llm: FakeLLM, clock: FakeClock, device: FakePhone,
          journeys: list[str], **more: Any) -> tuple[Explorer, Book, AppSpace]:
    space = AppSpace(tmp_path)
    book = BookStore(space, clock=clock.now).open(APP.id, "android")
    for i, name in enumerate(journeys):
        op = JourneyOp.parse({"op": "add", "name": name, "importance": 0.9 - i / 10,
                              "steps": ["open", "do"]})
        assert op is not None
        book.apply(op, "research", Origin.RESEARCH)
    record = RunRecord(run_id="run-1", app=APP.id, platform="android", model="fake",
                       effort="high", prompt_version="t", device=device.serial)
    explorer = Explorer(llm=llm, device=device, guard=Guard(PACKAGE), book=book,
                        recorder=Recorder(space.run("run-1")), quiet=QuietWindow(120, clock),
                        app=APP, platform=Platform.ANDROID, record=record, clock=clock.now,
                        sleep=lambda seconds: None,
                        **{"setup_moves": 0, "inventory_moves": 0, "background_checks": False,
                           **more})
    return explorer, book, space


























class ShiftingPhone(FakePhone):
    """A phone whose screen changes while the model is thinking: the first look shows one
    screen, every later look another."""

    def __init__(self, first: FakeScreen, later: FakeScreen) -> None:
        super().__init__([first, later], start=first.name, package=PACKAGE)
        self.later = later.name
        self.looks = 0

    def observe(self, screenshot: bool = True) -> Any:
        self.looks += 1
        if self.looks > 1:
            self.current = self.later
        return super().observe(screenshot)










def chip_phone() -> FakePhone:
    """A start screen with a chip that looks tappable and does nothing."""
    return FakePhone([
        FakeScreen("home", [BG, el(0, "Weather"), el(1, "Search")], taps={"Search": "search"}),
        FakeScreen("search", [BG, el(0, "Marie Curie")]),
    ], start="home", package=PACKAGE)




















def judged(verdict: str, reason: str = "seen") -> dict[str, Any]:
    return {"verdict": verdict, "reason": reason}


def with_verifier(tmp_path: Path, verdicts: list[dict[str, Any]], turns: list[dict[str, Any]],
                  journeys: list[str]) -> tuple[Book, FakeLLM]:
    clock, device = FakeClock(), phone()
    script, checks = iter(turns), iter(verdicts)

    def answer(request: Request) -> dict[str, Any]:
        if "check another agent's claim" in request.system:
            return next(checks)
        return next(script, turn())

    llm = FakeLLM(answer, clock, seconds=70)
    explorer, book, _ = setup(tmp_path, llm, clock, device, journeys, verifier=Verifier(llm))
    explorer.run()
    return book, llm


























































# ---- the theme a walk is made in ---------------------------------------------------------------
THEME_ASKED = "this walk needs its light theme"


def themed(tmp_path: Path, app_theme: dict[str, str], journeys: list[str],
           switch_works: bool = True, **more: Any) -> tuple[Explorer, Book, AppSpace, FakeLLM]:
    """An explorer on an app that shows `app_theme["now"]`, measured by a stand-in for the
    screenshot's brightness. The scripted agent "switches the theme" when it is asked to."""
    clock, device = FakeClock(), phone()

    def answer(request: Request) -> dict[str, Any]:
        if THEME_ASKED in request.prompt:
            if switch_works:
                app_theme["now"] = "light"
            return turn(state="completed", screen="Settings, theme")
        return turn(state="completed", screen="Home")

    llm = FakeLLM(answer, clock, seconds=10)
    explorer, book, space = setup(tmp_path, llm, clock, device, journeys, theme="light",
                                  theme_seen=lambda png: app_theme["now"], **more)
    return explorer, book, space, llm


def asked_to_switch(llm: FakeLLM) -> int:
    return sum(1 for r in llm.requests if THEME_ASKED in r.prompt)










def home_always_dark(tmp_path: Path, app: dict[str, str], switch_works: bool
                     ) -> tuple[Explorer, FakeLLM, AppSpace]:
    """An app whose start screen is dark in every theme (a feed over a black backdrop);
    its other screens follow the app's theme. Each journey goes through three screens."""
    clock, device = FakeClock(), phone()
    walked: dict[str, int] = {}

    def answer(request: Request) -> dict[str, Any]:
        if THEME_ASKED in request.prompt:
            if switch_works:
                app["now"] = "light"
            return turn(state="completed", screen="Settings, theme")
        if "The journey you are walking" not in request.prompt:
            return turn(state="completed", screen="Home")
        journey = request.prompt.split("[", 1)[1].split("]", 1)[0]
        walked[journey] = walked.get(journey, 0) + 1
        return [turn(tap(1), screen="Home"), turn(tap(1), screen="Search"),
                turn(state="completed", screen="Article")][walked[journey] - 1]

    llm = FakeLLM(answer, clock, seconds=10)
    explorer, _, space = setup(
        tmp_path, llm, clock, device, ["Search and read", "Read again"], theme="light",
        theme_seen=lambda png: "dark" if device.current == "home" else app["now"])
    return explorer, llm, space














GATED = {"op": "add", "name": "See bikes on the map", "goal": "find a bike nearby",
         "entry_point": "the map's layers button", "steps": ["Tap \"Layers\"", "Tap \"Bikes\""],
         "conditions": [{"kind": "region", "detail": "only where bike share runs"},
                        {"kind": "feature_flag", "detail": "Experimental regions on"}]}


def gated_prompt(moves_used: int, origin: Origin = Origin.RESEARCH) -> str:
    book = Book(APP.id, "android", clock=FakeClock().now)
    op = JourneyOp.parse(GATED)
    assert op is not None
    book.apply(op, origin.value, origin)
    obs = Observation(png=PNG, elements=(el(0, "Layers"),), foreground=PACKAGE,
                      size=(1080, 2400))
    _, prompt = prompts.turn_parts(APP, Platform.ANDROID, obs, book.journeys, book.journeys[0],
                                   moves_used, 30, [], [])
    return prompt








# ---- what the guard is handed, and what the model is shown ---------------------------------






