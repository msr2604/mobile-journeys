"""Coverage: which code screens were showing, and what share of the map was reached."""

from journey.coverage import Seen, measure, seen_from_steps
from journey.device.showing import parse_showing
from journey.source.model import Scope, SourceMap, SourcePath, SourceScreen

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
