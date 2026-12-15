"""Coverage: which code screens were showing, and what share of the map was reached."""

import json
from pathlib import Path

from journey_core.screen import Element, Observation, screen_from_dict, screen_to_dict
from journey_walker.device.android.showing import parse_showing

from journey.coverage import (
    Seen,
    measure,
    measure_walks,
    screen_words,
    seen_by_text,
    seen_from_steps,
)
from journey.source import Scope, SourceMap, SourcePath, SourceScreen

DUMP = """TASK 12:
  ACTIVITY org.wikipedia/.main.MainActivity 5e1f pid=4242
    Local FragmentActivity 5e1f State:
      Added Fragments:
        #0: MainFragment{aaa111} (id)
      Active Fragments:
        MainFragment{aaa111} (0f5 id=0x7f09)
          mState=7 mHidden=false
          mView=androidx.constraintlayout.widget.ConstraintLayout{b1 V.E...... 0,0}
          Child FragmentManager:
            Active Fragments:
              HomeFragment{bbb222} (1c2)
                mState=7 mHidden=false
                mView=android.widget.FrameLayout{c1 V.E...... 0,0}
              HistoryFragment{ccc333} (2d3)
                mState=7 mHidden=false
                mView=android.widget.FrameLayout{c2 G.E...... 0,0}
              SavedFragment{ddd444} (3e4)
                mState=5 mHidden=false
        OldDialog{eee555} (4f5)
          mState=7 mHidden=true
            NestedInHidden{fff666} (5a6)
              mState=7 mHidden=false
  ACTIVITY com.other/.Other 77 pid=1
"""


def test_only_the_activity_and_visible_resumed_fragments_count() -> None:
    assert parse_showing(DUMP, "org.wikipedia") == ("MainActivity", "MainFragment", "HomeFragment")


def test_another_app_in_front_shows_nothing_of_ours() -> None:
    assert parse_showing(DUMP, "org.example") == ()
    assert parse_showing("", "org.wikipedia") == ()


def source() -> SourceMap:
    def screen(name: str, scope: Scope = Scope.IN) -> SourceScreen:
        return SourceScreen(name, "activity", f"{name}.kt", 1, scope)

    return SourceMap(
        app="demo", platform="android", root="", commit="", start="Main",
        screens=[screen("Main"), screen("Home"), screen("Article"), screen("Settings"),
                 screen("Login", Scope.SIGN_IN)],
        paths=[SourcePath("Main", "Home"), SourcePath("Home", "Article"),
               SourcePath("Main", "Settings"), SourcePath("Article", "Settings"),
               SourcePath("Main", "Login", scope=Scope.SIGN_IN)])


def test_screens_and_paths_are_counted_against_what_is_in_scope() -> None:
    steps = [Seen(("Main", "Home"), fresh_start=True),   # launch: Main hosts Home
             Seen(("Article",)),       # Home -> Article
             Seen(("Main", "Home")),   # back: no Article -> Main path exists
             Seen(("Login",)),         # out of scope: listed, not counted
             Seen(("Mystery",))]       # a screen the source reader does not know
    cov = measure(source(), steps)
    assert (cov.screens_reached, cov.screens_in_scope) == (3, 4)
    assert cov.missed == ["Settings"]
    assert cov.covered_paths == ["Home -> Article", "Main -> Home"]
    assert (cov.paths_covered, cov.paths_in_scope) == (2, 4)
    assert cov.out_of_scope_reached == ["Login"]
    assert cov.unknown_reached == ["Mystery"]
    assert cov.to_dict()["screen_share"] == 0.75
    assert cov.to_dict()["path_share"] == 0.5


def test_nothing_walked_is_zero_not_an_error() -> None:
    cov = measure(source(), [])
    assert cov.screen_share == 0.0
    assert cov.path_share == 0.0


def test_reopening_the_app_is_not_a_path_from_the_last_screen() -> None:
    walked = [Seen(("Article",), fresh_start=True), Seen(("Settings",))]
    assert measure(source(), walked).covered_paths == ["Article -> Settings"]
    restarted = [Seen(("Article",), fresh_start=True), Seen(("Settings",), fresh_start=True)]
    assert measure(source(), restarted).covered_paths == []


def test_steps_from_the_log_carry_the_restart_marker() -> None:
    steps = [{"showing": ["Main"], "fresh_start": True}, {"showing": ["Home"]}, {}]
    assert seen_from_steps(steps) == [Seen(("Main",), True), Seen(("Home",), False),
                                      Seen((), False)]


def compose_source() -> SourceMap:
    def dest(name: str, texts: list[str]) -> SourceScreen:
        return SourceScreen(name, "compose", "Nav.kt", 1, texts=texts)

    return SourceMap(
        app="demo", platform="android", root="", commit="", start="MainActivity",
        screens=[SourceScreen("MainActivity", "activity", "Main.kt", 1),
                 dest("HOME", ["Open navigation drawer"]), dest("SETTINGS", ["App theme"])],
        paths=[SourcePath("MainActivity", "HOME"), SourcePath("HOME", "SETTINGS")])


def tree(*texts: str, app: str = "com.example") -> dict[str, object]:
    """A saved look at the phone, written as the explorer writes it."""
    elements = [Element(0, "android.widget.ImageButton", desc="Open navigation  drawer",
                        package=app),
                *(Element(i, "android.widget.TextView", text=t, package=app)
                  for i, t in enumerate(texts, 1))]
    return screen_to_dict(Observation(b"", tuple(elements), app, (1080, 1920)))


def test_a_compose_destination_is_seen_by_its_own_words(tmp_path: Path) -> None:
    shots = tmp_path / "shots"
    shots.mkdir()
    (shots / "1.json").write_text(json.dumps(tree()))
    (shots / "2.json").write_text(json.dumps(tree("App theme")))
    (shots / "3.json").write_text(json.dumps(tree("App theme", app="com.android.chrome")))
    steps = [{"showing": ["MainActivity"], "fresh_start": True, "tree": "shots/1.json"},
             {"showing": ["MainActivity"], "tree": "shots/2.json"},
             {"showing": [], "tree": "shots/3.json"},      # another app in front: not read
             {"showing": ["MainActivity"], "tree": "shots/missing.json"}]
    seen = seen_from_steps(steps, compose_source(), tmp_path)
    # the drawer's description is HOME's alone; "App theme" is on screen too in step 2
    assert [s.by_text for s in seen] == [("HOME",), ("HOME", "SETTINGS"), (), ()]
    cov = measure(compose_source(), seen)
    assert cov.reached == ["HOME", "MainActivity", "SETTINGS"]
    assert cov.reached_by_text == ["HOME", "SETTINGS"]
    assert cov.covered_paths == ["HOME -> SETTINGS", "MainActivity -> HOME"]
    # without the run's folder, nothing is read from the screen
    assert measure(compose_source(), seen_from_steps(steps)).reached == ["MainActivity"]


def test_an_ios_walk_reads_words_while_the_app_is_in_front(tmp_path: Path) -> None:
    # iOS names no screen at any step: the app most often in front stands in for it
    shots = tmp_path / "shots"
    shots.mkdir()
    (shots / "1.json").write_text(json.dumps(tree(app="org.demo")))
    (shots / "2.json").write_text(json.dumps(tree("App theme", app="org.demo")))
    (shots / "3.json").write_text(json.dumps(tree("App theme", app="com.apple.springboard")))
    steps = [{"showing": [], "fresh_start": True, "tree": "shots/1.json"},
             {"showing": [], "tree": "shots/2.json"},
             {"showing": [], "tree": "shots/3.json"}]      # the home screen: not read
    seen = seen_from_steps(steps, compose_source(), tmp_path)
    assert [s.by_text for s in seen] == [("HOME",), ("HOME", "SETTINGS"), ()]
    assert measure(compose_source(), seen).reached == ["HOME", "SETTINGS"]


def test_words_count_only_in_the_apps_own_window() -> None:
    other = Observation(b"", (Element(0, "android.widget.TextView", text="App theme",
                                      package="com.android.systemui"),), "com.example", (1, 1))
    assert screen_words(other) == set()
    on_screen = screen_words(screen_from_dict(tree("App  theme")))
    assert seen_by_text(compose_source(), on_screen) == ("HOME", "SETTINGS")


def worded_source() -> SourceMap:
    """A host start screen with a tab bar, and three screens drawn inside it."""
    def dest(name: str, texts: list[str]) -> SourceScreen:
        return SourceScreen(name, "flutter", f"{name}.dart", 1, texts=texts)

    return SourceMap(
        app="demo", platform="android", root="", commit="", start="Shell",
        screens=[dest("Shell", ["Lists", "Scan a code"]),
                 dest("Product", ["My compatibility", "Matches"]),
                 dest("Settings", ["App settings", "Crash reports"]),
                 dest("Editor", ["Food processing level"])],
        paths=[])


def test_a_word_in_another_case_is_not_a_screens_own() -> None:
    # a server's "App Settings" or "APP SETTINGS" is not the app's own "App settings"
    def look(*texts: str) -> set[str]:
        return screen_words(screen_from_dict(tree(*texts)))

    assert seen_by_text(worded_source(), look("App Settings", "APP SETTINGS")) == ()
    assert seen_by_text(worded_source(), look("App   settings")) == ("Settings",)


def test_a_single_word_gives_way_to_a_screen_seen_by_more_words() -> None:
    source = worded_source()
    # the product page shows a product whose data repeats the editor's word
    on_product = {"My compatibility", "Matches", "Food processing level"}
    assert seen_by_text(source, on_product) == ("Product",)
    # alone, one word still names its screen; two screens of one word each are both kept
    assert seen_by_text(source, {"Food processing level"}) == ("Editor",)
    assert seen_by_text(source, {"Food processing level", "Crash reports"}) == (
        "Editor", "Settings")
    # the start screen's frame neither gives way nor pushes another screen out
    assert seen_by_text(source, {"Lists", "Scan a code", "Crash reports"}) == (
        "Settings", "Shell")
    assert seen_by_text(source, {"Lists", "App settings", "Crash reports"}) == (
        "Settings", "Shell")


def test_a_word_that_gave_way_is_not_trusted_again_in_the_walk(tmp_path: Path) -> None:
    looks = [("Matches", "My compatibility", "Food processing level"),   # product page
             ("Food processing level",),          # its Health tab: the editor's word only
             ("Food processing level",)]
    for i, texts in enumerate(looks):
        (tmp_path / f"{i}.json").write_text(json.dumps(tree(*texts)))
    steps = [{"showing": ["MainActivity"], "tree": f"{i}.json"} for i in range(len(looks))]
    seen = seen_from_steps(steps, worded_source(), tmp_path)
    assert [s.by_text for s in seen] == [("Product",), (), ()]
    # a new walk starts trusting again: it never saw the word beside the product page
    later = seen_from_steps(steps[1:], worded_source(), tmp_path)
    assert [s.by_text for s in later] == [("Editor",), ("Editor",)]


def test_walks_of_one_app_are_covered_all_together() -> None:
    source = SourceMap("app", "android", "", "abc", "Main",
                       [SourceScreen(n, "activity", n, 1) for n in ("Main", "Search", "Settings")],
                       [SourcePath("Main", "Search"), SourcePath("Search", "Settings"),
                        SourcePath("Main", "Settings")])
    first = [Seen(("Main",), True), Seen(("Search",))]
    second = [Seen(("Settings",)), Seen(("Main",)), Seen(("Settings",)), Seen((), False, ())]
    cov = measure_walks(source, [first, second])
    assert cov.walks == 2
    assert cov.reached == ["Main", "Search", "Settings"]
    # the second walk starts over: Search (end of the first) did not lead to Settings
    assert cov.covered_paths == ["Main -> Search", "Main -> Settings"]
    assert measure(source, first).walks == 1
    assert measure_walks(source, [first]).to_dict() == measure(source, first).to_dict()


def test_two_screens_seen_only_by_their_words_make_no_path() -> None:
    def screen(name: str) -> SourceScreen:
        return SourceScreen(name, "destination", f"{name}.kt", 1, Scope.IN)

    source = SourceMap(app="demo", platform="android", root="", commit="", start="Main",
                       screens=[screen("Main"), screen("Feed"), screen("Profile")],
                       paths=[SourcePath("Main", "Feed"), SourcePath("Feed", "Profile")])
    got = measure(source, [Seen(("Main",), True, ("Feed", "Profile"))])
    assert got.covered_paths == ["Main -> Feed"]             # Main hosts Feed; not Feed -> Profile
