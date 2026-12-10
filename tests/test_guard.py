"""The guard: what the agent may never do, whatever it was told."""

from pathlib import Path

import pytest
from journey_core.screen import Element, Observation
from journey_core.testing import PNG, el
from journey_core.workspace import Workspace
from journey_walker.safety import Guard

from journey import pipeline
from journey.catalog import Platform, find_app
from journey.config import Settings

APP = "com.example"


def screen(*elements: Element, keyboard: bool = False) -> Observation:
    return Observation(png=PNG, elements=tuple(elements), foreground=APP, size=(1080, 2400),
                       keyboard=keyboard)


def tap(guard: Guard, obs: Observation, index: int) -> tuple[bool, str]:
    verdict = guard.check_tap(obs, *obs.elements[index].center)
    return verdict.ok, verdict.reason


FULL_PAGE = el(9, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400))
































































def row(index: int, label: str, bounds: tuple[int, int, int, int]) -> Element:
    return el(index, label, bounds=bounds, in_list=True)


















# ---- a page that scrolls ------------------------------------------------------------------




# ---- a yes that says a little more ---------------------------------------------------------




# ---- clearing what is typed is not clearing the user's data ----------------------------------


# ---- Enter ----------------------------------------------------------------------------------
def field(text: str, rid: str) -> Element:
    return el(0, text, cls="android.widget.EditText", clickable=False, editable=True,
              resource_id=f"{APP}:id/{rid}")






# ---- a row that can be swiped away -------------------------------------------------------------


# ---- the system's own dialogs ------------------------------------------------------------------


# ---- the on-screen keyboard, secret fields, and text in one form --------------------------























# ---- the control picked, and every control under the point ----------------------------------
CHAT = "com.searchlight.chat"        # a package whose own name says "search"


def on(package: str, *elements: Element, foreground: str | None = None,
       overlays: tuple[Element, ...] = ()) -> Observation:
    return Observation(png=PNG, elements=tuple(elements),
                       foreground=package if foreground is None else foreground,
                       size=(1080, 2400), overlays=overlays)


def page_with_a_bar(label: str, **bar: object) -> Observation:
    """A page whose small link has scrolled under the centre of a wide bottom button."""
    return on(CHAT,
              el(0, "", cls="android.widget.FrameLayout", clickable=False,
                 bounds=(0, 0, 1080, 2400), package=CHAT),
              el(1, label, bounds=(0, 2148, 1080, 2337), package=CHAT, **bar),
              el(2, "lunar day", cls="android.view.View", bounds=(480, 2218, 600, 2268),
                 package=CHAT),
              el(3, "tides", cls="android.view.View", bounds=(100, 900, 220, 950),
                 package=CHAT))








# ---- only the app under test is touched -----------------------------------------------------
def store_in_front() -> Observation:
    """The app opened the store ("update required"); going back did not leave it."""
    store = "com.android.vending"
    return on(CHAT,
              el(0, "", cls="android.widget.FrameLayout", clickable=False,
                 bounds=(0, 0, 1080, 2400), package=store),
              el(1, "Install", bounds=(100, 1000, 980, 1120), package=store),
              el(2, "", cls="android.view.View", clickable=False, bounds=(0, 1300, 1080, 2200),
                 package=store),
              foreground=store)










# ---- a yes under an agreement, or under a question about any of the hard things -------------
def asked(question: str, button: str) -> tuple[bool, str]:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    obs = on(CHAT, frame,
             el(1, "Welcome", clickable=False, bounds=(100, 600, 980, 700), package=CHAT),
             el(2, question, clickable=False, bounds=(100, 1000, 980, 1200), package=CHAT),
             el(3, button, bounds=(600, 1300, 980, 1420), package=CHAT),
             el(4, "Not now", bounds=(100, 1300, 480, 1420), package=CHAT))
    verdict = Guard(CHAT, restorable=True).check_tap(obs, *obs.elements[3].center,
                                                     picked=obs.elements[3])
    assert Guard(CHAT).check_tap(obs, *obs.elements[4].center, picked=obs.elements[4]).ok
    return verdict.ok, verdict.reason






# ---- swipes ---------------------------------------------------------------------------------
def slider(label: str, *more: Element, cls: str = "android.view.View") -> Observation:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    track = el(1, label, cls=cls, clickable=False, bounds=(60, 1900, 1020, 2040), package=CHAT)
    thumb = el(2, "", cls="android.view.View", bounds=(70, 1910, 190, 2030), package=CHAT)
    return on(CHAT, frame, track, thumb, *more)










# ---- the clipboard, saved passwords, and a long press on a text field -----------------------




# ---- typing ---------------------------------------------------------------------------------
def box(index: int, text: str = "", rid: str = "", package: str = CHAT,
        cls: str = "android.widget.EditText", **more: object) -> Element:
    return el(index, text, cls=cls, clickable=False, editable=True, package=package,
              resource_id=f"{package}:id/{rid}" if rid else "", **more)










# ---- words the lists lacked ------------------------------------------------------------------












@pytest.mark.parametrize(("app", "saves"), [("joplin", True), ("wikipedia", False)])
def test_a_walk_lets_save_changes_through_only_for_an_app_with_no_account(
        tmp_path: Path, app: str, saves: bool) -> None:
    ctx = pipeline.Context(Settings(home=tmp_path), Workspace(tmp_path), find_app(app),
                           Platform.ANDROID)
    guard = pipeline.guard_for(ctx, APP)
    assert guard.local_saves is saves
    assert not guard.restorable


def test_deleting_needs_a_snapshot_and_a_phone_with_no_account(tmp_path: Path) -> None:
    ctx = pipeline.Context(Settings(home=tmp_path), Workspace(tmp_path), find_app("wikipedia"),
                           Platform.ANDROID)
    assert pipeline.guard_for(ctx, APP, "clean", signed_out=True).restorable
    assert not pipeline.guard_for(ctx, APP, "clean", signed_out=False).restorable
    assert not pipeline.guard_for(ctx, APP, "clean").restorable      # not known: not allowed
    assert not pipeline.guard_for(ctx, APP, "", signed_out=True).restorable




def typed(guard: Guard, text: str) -> Guard:
    field = el(0, "Add title", cls="android.widget.EditText", editable=True)
    assert guard.check_type(field, text, submit=False).ok
    guard.note_typed(text)
    return guard












