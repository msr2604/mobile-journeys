"""Stage 2: counts that were wrong on common shapes of code, each on a small made-up app.

Compose routes named `X.ROUTE`, folders of other targets (a watch or TV app, a widget), the
"signed in?" rule on code it cannot read plainly, a hosting controller and the view it
hosts, JavaScript without semicolons, and files that are not the app's own.
"""

from pathlib import Path

import pytest

from journey.catalog import App, Framework, Platform
from journey.errors import ConfigError
from journey.source import analyze, scan
from journey.source.lang import js, kotlin
from journey.source.model import SourceMap
from journey.source.scope import sign_in_gate


def demo(framework: str = "native", source_subdir: str = "") -> App:
    return App(id="demo", name="Demo", kind="reference", framework=Framework.parse(framework),
               account="optional", android_package="com.example", ios_bundle="com.example",
               android_repo="x/y", ios_repo="x/z", source_subdir=source_subdir)


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def paths(source: SourceMap) -> set[tuple[str, str]]:
    return {(p.src, p.dst) for p in source.paths}


# --- Compose destinations named by a ROUTE constant ---------------------------------------

def test_compose_destinations_named_x_dot_route_are_one_screen_each(tmp_path: Path) -> None:
    write(tmp_path, {"Nav.kt": """
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = HomeScreen.ROUTE) {
                composable(HomeScreen.ROUTE) {
                    Home(onOpen = { nav.navigate(DetailScreen.ROUTE) })
                }
                composable(DetailScreen.ROUTE) {
                    Detail(onSettings = { nav.navigate(SettingsScreen.ROUTE) })
                }
                composable(route = SettingsScreen.ROUTE) { Settings() }
            }
        }"""})
    source = analyze(demo("native-compose"), Platform.ANDROID, tmp_path)
    assert {s.name for s in source.screens} == {"HomeScreen", "DetailScreen", "SettingsScreen"}
    assert source.start == "HomeScreen"
    assert paths(source) == {("HomeScreen", "DetailScreen"), ("DetailScreen", "SettingsScreen")}


def test_a_compose_name_declared_in_two_places_is_said(tmp_path: Path) -> None:
    write(tmp_path, {
        "Phone.kt": "fun A(nav: NavController) { NavHost(nav, startDestination = HOME) {\n"
                    "    composable(HOME) { Home() }\n    composable(LIST) { Items() }\n} }",
        "Tablet.kt": "fun B(nav: NavController) { NavHost(nav, startDestination = HOME) {\n"
                     "    composable(HOME) { WideHome() }\n} }"})
    source = analyze(demo("native-compose"), Platform.ANDROID, tmp_path)
    assert sorted(s.name for s in source.screens) == ["HOME", "LIST"]
    assert any("declared in more than one place" in n and "HOME" in n for n in source.notes)


# --- other targets -------------------------------------------------------------------------

@pytest.mark.parametrize("folder", [
    "wear", "tv", "automotive", "Acme TV App", "Acme Watch App", "AcmeKitWatch",
    "WatchKit Extension", "TodayWidget", "WidgetExtension", "Share Extension", "App Clip",
    "AcmeClip", "CarPlay", "tvOS"])
def test_a_top_folder_named_for_another_target_is_not_the_phone_app(folder: str) -> None:
    assert scan.other_target(f"{folder}/Sources/Home.swift") == folder
    assert scan.skipped(f"{folder}/Sources/Home.swift")


@pytest.mark.parametrize("relative", [
    "app/src/main/java/com/acme/widget/ClockView.kt",      # below the top: the app's code
    "lib/widgets/home_page.dart", "src/extensions/strings.ts",
    "Watchlist/WatchlistViewController.swift", "TVGuide/Guide.swift", "Carousel/Card.swift",
    "Wear.kt"])                                              # a file, not a folder
def test_only_a_top_folder_that_ends_in_a_target_word_is_another_target(relative: str) -> None:
    assert scan.other_target(relative) == ""


def test_watch_and_tv_screens_are_left_out_and_the_map_says_how_many(tmp_path: Path) -> None:
    manifest = ('<manifest><application><activity android:name=".{name}"><intent-filter>'
                '<category android:name="android.intent.category.LAUNCHER" /></intent-filter>'
                "</activity></application></manifest>")
    write(tmp_path, {
        "app/src/main/AndroidManifest.xml": manifest.format(name="MainActivity"),
        "app/src/main/java/MainActivity.kt":
            "class MainActivity : AppCompatActivity() { fun go() { ListFragment2() } }",
        "app/src/main/java/ListFragment2.kt": "class ListFragment2 : Fragment()",
        "wear/src/main/AndroidManifest.xml": manifest.format(name="WearActivity"),
        "wear/src/main/java/WearActivity.kt": "class WearActivity : ComponentActivity()",
        "wear/src/main/java/WearListFragment.kt": "class WearListFragment : Fragment()",
        "tv/src/main/java/TvBrowseFragment.kt": "class TvBrowseFragment : Fragment()",
        "AcmeWidget/src/main/java/Glance.kt": "class Glance : AppWidgetProvider()"})
    source = analyze(demo(), Platform.ANDROID, tmp_path)
    assert {s.name for s in source.screens} == {"MainActivity", "ListFragment2"}
    assert source.start == "MainActivity"
    note = next(n for n in source.notes if "other targets" in n)
    assert note.startswith("3 folders of other targets")
    assert "AcmeWidget 0, tv 1, wear 2" in note


def test_an_app_without_other_targets_gets_no_note_about_them(tmp_path: Path) -> None:
    write(tmp_path, {"Home.swift": "class HomeViewController: UIViewController {}"})
    source = analyze(demo(), Platform.IOS, tmp_path)
    assert not any("other targets" in n for n in source.notes)


# --- the "signed in?" rule -----------------------------------------------------------------

def gate(tmp_path: Path, lines: list[str], line: int, name: str = "A.kt") -> str:
    (tmp_path / name).write_text("\n".join(lines))
    return sign_in_gate(tmp_path, f"{name}:{line}")


def test_an_else_if_branch_is_not_inside_the_if_above_it(tmp_path: Path) -> None:
    code = ["fun open() {",
            "    if (account.isLoggedIn) {",
            "        show(Inbox())",
            "    } else if (firstRun) {",
            "        show(Welcome())",
            "    } else {",
            "        show(Promo())",
            "    }",
            "}"]
    assert "isLoggedIn" in gate(tmp_path, code, 3)
    assert gate(tmp_path, code, 5) == ""
    assert gate(tmp_path, code, 7) == ""


def test_an_else_if_that_checks_sign_in_gates_its_own_body(tmp_path: Path) -> None:
    code = ["fun open() {",
            "    if (firstRun) {",
            "        show(Welcome())",
            "    } else if (account.isLoggedIn) {",
            "        show(Inbox())",
            "    } else {",
            "        show(Promo())",
            "    }",
            "}"]
    assert gate(tmp_path, code, 3) == ""
    assert "isLoggedIn" in gate(tmp_path, code, 5)
    assert gate(tmp_path, code, 7) == ""


@pytest.mark.parametrize("line", [
    "    val first = if (user.isLoggedIn) MainTabs() else Welcome()",
    "    let first = user.isLoggedIn ? MainTabs() : Welcome()",
    "    guard isLoggedIn else { present(OnboardingViewController()); return }",
])
def test_a_line_that_holds_both_branches_is_not_decided(tmp_path: Path, line: str) -> None:
    assert gate(tmp_path, ["fun open() {", line, "}"], 2) == ""


def test_the_block_of_a_swift_guard_is_the_signed_out_branch(tmp_path: Path) -> None:
    code = ["func open() {",
            "    guard session.isLoggedIn else {",
            "        present(OnboardingViewController())",
            "        return",
            "    }",
            "    present(InboxViewController())",
            "}"]
    assert gate(tmp_path, code, 3, "A.swift") == ""
    not_signed_out = [line.replace("session.isLoggedIn", "!session.isLoggedIn")
                      for line in code]
    assert "isLoggedIn" in gate(tmp_path, not_signed_out, 3, "B.swift")


def test_a_line_with_a_signed_in_and_a_signed_out_word_is_not_decided(tmp_path: Path) -> None:
    code = ["fun open() {",
            "    if (Account.isLoggedIn && !Account.isTemporaryAccount) {",
            "        show(Inbox())",
            "    } else {",
            "        show(Login())",
            "    }",
            "}"]
    assert gate(tmp_path, code, 3) == ""
    assert gate(tmp_path, code, 5) == ""


def test_the_else_of_a_check_mixed_with_other_conditions_is_not_decided(
        tmp_path: Path) -> None:
    code = ["fun open() {",
            "    if (flow is Upsell || flow is LoggedOut) {",
            "        show(Plans())",
            "    } else {",
            "        show(Recommendations())",
            "    }",
            "    if (hasItems && account.isLoggedIn) {",
            "        show(Inbox())",
            "    }",
            "}"]
    assert gate(tmp_path, code, 5) == ""
    assert "isLoggedIn" in gate(tmp_path, code, 8)      # "this and signed in" is sure


def test_not_a_guest_is_not_taken_for_signed_in_and_its_else_is_not_gated(
        tmp_path: Path) -> None:
    code = ["fun open() {",
            "    if (!user.isGuest) {",
            "        show(Profile())",
            "    } else {",
            "        show(Welcome())",
            "    }",
            "}"]
    assert gate(tmp_path, code, 3) == ""
    assert gate(tmp_path, code, 5) == ""


def test_a_permission_that_is_authorized_is_not_a_sign_in_check(tmp_path: Path) -> None:
    code = ["func scan() {",
            "    if AVCaptureDevice.authorizationStatus(for: .video) == .authorized {",
            "        present(ScannerViewController())",
            "    }",
            "}"]
    assert gate(tmp_path, code, 3, "A.swift") == ""


def test_a_word_in_a_string_or_a_comment_is_not_a_check(tmp_path: Path) -> None:
    code = ["fun open() {",
            '    log("user is authenticated"); startActivity(Home())',
            "    if (ready) { // only when isLoggedIn",
            "        startActivity(Feed())",
            "    }",
            "}"]
    assert gate(tmp_path, code, 2) == ""
    assert gate(tmp_path, code, 4) == ""


def test_a_signed_in_word_that_is_only_an_argument_is_not_a_check(tmp_path: Path) -> None:
    code = ["fun Graph(isLoggedIn: Boolean) {",
            "    Home(isLoggedIn = isLoggedIn, onOpen = { nav.navigate(Detail) })",
            "    observe(session.isLoggedIn) { value ->",
            "        show(Banner())",
            "    }",
            "}"]
    assert gate(tmp_path, code, 2) == ""
    assert gate(tmp_path, code, 4) == ""


def test_a_check_written_as_equals_false_is_read_as_signed_out(tmp_path: Path) -> None:
    code = ["fun open() {",
            "    if (session.isLoggedIn() == false) {",
            "        show(Welcome())",
            "    } else {",
            "        show(Inbox())",
            "    }",
            "}"]
    assert gate(tmp_path, code, 3) == ""
    assert "isLoggedIn" in gate(tmp_path, code, 5)


def test_code_after_a_one_line_else_is_outside_the_check(tmp_path: Path) -> None:
    code = ["fun open() {",
            "    if (isLoggedOut) {",
            "        show(Welcome())",
            "    } else { count() }",
            "    show(Help())",
            "}"]
    assert gate(tmp_path, code, 5) == ""


# --- a hosting controller and the view it hosts ---------------------------------------------

HOSTING = {
    "AppDelegate.swift": "class AppDelegate { func start() { show(HomeViewController()) } }",
    "HomeViewController.swift": """
        class HomeViewController: UIViewController {
            func settings() { show(SettingsViewController(), sender: self) }
            func help() { present(SheetController(rootView: HelpView()), animated: true) }
        }""",
    "SettingsViewController.swift": """
        final class SettingsViewController: UIHostingController<SettingsView> {
            init() { super.init(rootView: SettingsView()) }
        }""",
    "SettingsView.swift": """
        struct SettingsView: View {
            var body: some View {
                NavigationLink { AboutView() } label: { Text("About this app") }
            }
        }""",
    "AboutView.swift": "struct AboutView: View { var body: some View { Text(\"About\") } }",
    "HelpView.swift": "struct HelpView: View { var body: some View { Text(\"Help\") } }",
    "SheetController.swift":
        "class SheetController<Content: View>: UIHostingController<Content> {}",
}


def test_a_hosting_controller_and_the_view_it_hosts_are_one_screen(tmp_path: Path) -> None:
    source = analyze(demo(), Platform.IOS, write(tmp_path, HOSTING))
    assert {s.name: s.kind for s in source.screens} == {
        "HomeViewController": "view_controller", "SettingsViewController": "view_controller",
        "AboutView": "swiftui", "HelpView": "swiftui"}
    assert paths(source) == {("HomeViewController", "SettingsViewController"),
                             ("HomeViewController", "HelpView"),
                             ("SettingsViewController", "AboutView")}   # the view's own path


def test_a_hosting_controller_alone_is_still_a_screen_for_a_uikit_app(tmp_path: Path) -> None:
    source = analyze(demo("uikit"), Platform.IOS, write(tmp_path, HOSTING))
    assert {s.name for s in source.screens} == {"HomeViewController", "SettingsViewController"}


# --- reading files ---------------------------------------------------------------------------

def test_imports_are_read_in_javascript_without_semicolons() -> None:
    found = js.imports("import 'react-native-gesture-handler'\n"
                       "import HomeScreen from './screens/Home'\n"
                       "import Detail, {\n  helper,\n} from './screens/Detail'\n"
                       "import * as Tools from './tools'\n")
    assert {(i.local, i.module, i.imported) for i in found} == {
        ("HomeScreen", "./screens/Home", "default"), ("Detail", "./screens/Detail", "default"),
        ("helper", "./screens/Detail", "helper"), ("Tools", "./tools", "*")}


def test_a_linked_file_is_not_read_as_the_apps_code(tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "Secret.kt").write_text("class SecretFragment : Fragment()")
    repo = tmp_path / "repo"
    write(repo, {"Home.kt": "class HomeFragment : Fragment()"})
    (repo / "Link.kt").symlink_to(outside / "Secret.kt")
    assert [p.name for p in scan.source_files(repo, (".kt",))] == ["Home.kt"]
    assert set(scan.index_classes(repo, (".kt",))) == {"HomeFragment"}


def test_a_file_too_large_to_be_written_by_hand_is_left_out(tmp_path: Path) -> None:
    write(tmp_path, {"Home.kt": "class HomeFragment : Fragment()",
                     "Made.kt": "class MadeFragment : Fragment()\n"
                                + "// filler\n" * (scan.MAX_FILE_BYTES // 10 + 1)})
    assert [p.name for p in scan.source_files(tmp_path, (".kt",))] == ["Home.kt"]


def test_a_very_long_chain_of_superclasses_is_followed(tmp_path: Path) -> None:
    classes = {f"C{i}": scan.ClassDef(f"C{i}", (f"C{i - 1}",) if i else ("Fragment",), "a.kt", i)
               for i in range(3000)}
    assert len(scan.descendants(classes, {"Fragment"})) == 3000


def test_two_screens_with_one_class_name_are_said(tmp_path: Path) -> None:
    write(tmp_path, {"a/ItemFragment.kt": "class ItemFragment : Fragment()",
                     "b/ItemFragment.kt": "class ItemFragment : Fragment()",
                     "b/Util.kt": "class Util", "a/Util.kt": "class Util"})
    source = analyze(demo("native-views"), Platform.ANDROID, tmp_path)
    assert [s.name for s in source.screens] == ["ItemFragment"]
    note = next(n for n in source.notes if "more than one file" in n)
    assert note.startswith("1 screen names")
    assert "ItemFragment" in note


def test_a_kotlin_constructor_on_its_own_line_keeps_the_base_class() -> None:
    found = kotlin.classes(
        "class FeedFragment\n    @Inject\n    constructor(private val api: Api) : Fragment()\n"
        "class Plain\n@Composable\nfun Screen(x: Int): Unit {}\n", "a.kt")
    assert {c.name: c.supers for c in found} == {"FeedFragment": ("Fragment",), "Plain": ()}


def test_a_source_subdir_that_leaves_the_checkout_is_refused(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (tmp_path / "other").mkdir()
    (repo / "inside").symlink_to(tmp_path / "other")
    with pytest.raises(ConfigError, match="leads out"):
        analyze(demo(source_subdir="inside"), Platform.ANDROID, repo)
