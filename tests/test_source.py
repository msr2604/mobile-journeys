"""Stage 2: screens, paths and scope read from a small made-up app's source."""

from pathlib import Path

import pytest

from journey.catalog import App, Framework, Platform, ScopeRule
from journey.errors import ConfigError
from journey.source import Scope, analyze, checkout
from journey.source.android import views as android
from journey.source.android.compose_texts import destination_texts
from journey.source.checkout import match_tag
from journey.source.code import strip_comments
from journey.source.model import SourceMap
from journey.source.registry import readers_for
from journey.source.scope import (
    INTERNAL_WORDS,
    SAFETY_WORDS,
    SIGN_IN_WORDS,
    name_words,
    sign_in_gate,
)

MANIFEST = """<manifest><application>
  <activity android:name=".MainActivity"><intent-filter>
    <category android:name="android.intent.category.LAUNCHER" /></intent-filter></activity>
  <activity android:name=".ArticleActivity" />
  <activity android:name=".LoginActivity" />
  <activity android:name=".WatchlistActivity" />
  <activity android:name=".DeveloperSettingsActivity" />
  <activity android:name=".OrphanActivity" />
  <activity android:name=".FeedbackActivity" />
  <activity android:name=".DonateActivity" />
  <activity android:name=".GooglePayActivity" />
  <activity android:name=".CardActivity" />
  <activity android:name=".EditSuccessActivity" />
  <activity android:name=".DisplaySettingsActivity" />
</application></manifest>"""

KOTLIN = {
    "MainActivity.kt": """
        class MainActivity : BaseActivity() {
            fun openArticle() { startActivity(ArticleActivity.newIntent(this)) }
            // startActivity(OrphanActivity.newIntent(this))   a comment is not a path
            fun openList() {
                if (AccountUtil.isLoggedIn) {
                    startActivity(WatchlistActivity.newIntent(this))
                } else {
                    startActivity(LoginActivity.newIntent(this))
                }
            }
            fun tabs() = TabAdapter(this)
            fun dev() { startActivity(DeveloperSettingsActivity.newIntent(this)) }
        }""",
    "BaseActivity.kt": "abstract class BaseActivity : AppCompatActivity()",
    "ArticleActivity.kt": """
        class ArticleActivity : BaseActivity() {
            fun share() { ShareDialog().show(supportFragmentManager, "share") }
            fun donate() { startActivity(DonateActivity.newIntent(this)) }
            fun saved() { startActivity(EditSuccessActivity.newIntent(this)) }
            fun display() { startActivity(DisplaySettingsActivity.newIntent(this)) }
        }""",
    "DonateActivity.kt": """
        class DonateActivity : BaseActivity() {
            fun pay() { startActivity(CardActivity.newIntent(this)) }
            fun wallet() { startActivity(GooglePayActivity.newIntent(this)) }
        }""",
    "CardActivity.kt": "class CardActivity : BaseActivity()",
    "GooglePayActivity.kt": "class GooglePayActivity : BaseActivity()",
    "EditSuccessActivity.kt": "class EditSuccessActivity : BaseActivity()",
    "DisplaySettingsActivity.kt": "class DisplaySettingsActivity : BaseActivity()",
    "ShareDialog.kt": "class ShareDialog : BottomSheetDialogFragment()",
    "TabAdapter.kt": """
        class TabAdapter(a: Any) {
            fun create() = HistoryFragment.newInstance()
        }""",
    "HistoryFragment.kt": "class HistoryFragment : Fragment()",
    "LoginActivity.kt": "class LoginActivity : BaseActivity()",
    "WatchlistActivity.kt": "class WatchlistActivity : BaseActivity()",
    "DeveloperSettingsActivity.kt": "class DeveloperSettingsActivity : BaseActivity()",
    "OrphanActivity.kt": "class OrphanActivity : BaseActivity()",
    "FeedbackActivity.kt": "class FeedbackActivity : BaseActivity()",
    "test/FakeActivity.kt": "class FakeActivity : BaseActivity()",
}


def demo_app(framework: str = "native", scope_rule: tuple[ScopeRule, ...] = ()) -> App:
    return App(id="demo", name="Demo", kind="reference", framework=Framework.parse(framework),
               account="optional", android_package="com.example", ios_bundle="com.example",
               android_repo="x/y", ios_repo="x/z", scope_rule=scope_rule)


@pytest.fixture
def android_root(tmp_path: Path) -> Path:
    src = tmp_path / "app/src/main"
    (src / "java").mkdir(parents=True)
    (src / "AndroidManifest.xml").write_text(MANIFEST)
    for name, code in KOTLIN.items():
        target = src / "java" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(code)
    return tmp_path


def test_android_screens_and_paths_are_found(android_root: Path) -> None:
    source = analyze(demo_app(), Platform.ANDROID, android_root)
    kinds = {s.name: s.kind for s in source.screens}
    assert kinds["MainActivity"] == "activity"
    assert kinds["ShareDialog"] == "dialog"
    assert kinds["HistoryFragment"] == "fragment"
    assert "BaseActivity" not in kinds            # a base class is not a screen
    assert "FakeActivity" not in kinds            # test code is not the app
    paths = {(p.src, p.dst) for p in source.paths}
    assert ("MainActivity", "ArticleActivity") in paths
    assert ("ArticleActivity", "ShareDialog") in paths
    assert ("MainActivity", "OrphanActivity") not in paths      # it was in a comment
    assert source.start == "MainActivity"
    site = next(p for p in source.paths if p.dst == "ArticleActivity").sites[0]
    assert site.endswith("MainActivity.kt:3")                   # every path names its line


def test_sign_in_and_internal_screens_are_out_of_scope_with_a_reason(android_root: Path) -> None:
    source = analyze(demo_app(), Platform.ANDROID, android_root)
    by_name = {s.name: s for s in source.screens}
    assert by_name["LoginActivity"].scope is Scope.SIGN_IN
    assert "name" in by_name["LoginActivity"].why
    assert by_name["WatchlistActivity"].scope is Scope.SIGN_IN     # behind `if (isLoggedIn)`
    assert "every way in" in by_name["WatchlistActivity"].why
    assert by_name["DeveloperSettingsActivity"].scope is Scope.INTERNAL
    assert by_name["ArticleActivity"].scope is Scope.IN
    gated = next(p for p in source.paths if p.dst == "WatchlistActivity")
    assert gated.scope is Scope.SIGN_IN
    assert "isLoggedIn" in gated.why


def test_a_screen_reached_through_a_helper_class_is_linked(android_root: Path) -> None:
    """MainActivity opens HistoryFragment through TabAdapter, which is not a screen."""
    source = analyze(demo_app(), Platform.ANDROID, android_root)
    by_name = {s.name: s for s in source.screens}
    assert by_name["HistoryFragment"].scope is Scope.IN
    assert by_name["OrphanActivity"].scope is Scope.UNLINKED       # nothing leads to it
    assert by_name["FeedbackActivity"].scope is Scope.UNLINKED
    summary = source.summary()
    assert summary["screens"] == 14
    assert summary["screens_in_scope"] == 5
    assert summary["screens_unlinked"] == 2
    assert summary["screens_safety"] == 4


def test_an_apps_own_reviewed_rules_are_applied(android_root: Path) -> None:
    app = demo_app(scope_rule=(ScopeRule("History", "sign_in", "history needs an account"),))
    source = analyze(app, Platform.ANDROID, android_root)
    history = next(s for s in source.screens if s.name == "HistoryFragment")
    assert history.scope is Scope.SIGN_IN
    assert history.why == "app rule: history needs an account"


def test_the_else_of_a_signed_out_check_counts_as_signed_in(tmp_path: Path) -> None:
    (tmp_path / "A.kt").write_text("\n".join([
        "fun open() {",
        "    if (!AccountUtil.isLoggedIn) {",
        "        startActivity(Promo.newIntent())",
        "    } else {",
        "        startActivity(Inbox.newIntent())",
        "    }",
        "    startActivity(Help.newIntent())",
        "}"]))
    assert sign_in_gate(tmp_path, "A.kt:3") == ""
    assert "isLoggedIn" in sign_in_gate(tmp_path, "A.kt:5")
    assert sign_in_gate(tmp_path, "A.kt:7") == ""
    assert sign_in_gate(tmp_path, "A.kt:99") == ""


def test_ios_screens_and_paths(tmp_path: Path) -> None:
    (tmp_path / "AppDelegate.swift").write_text(
        "class AppDelegate { func start() { let home = HomeViewController() } }")
    (tmp_path / "HomeViewController.swift").write_text("""
        class HomeViewController: UIViewController {
            func open() { show(ArticleViewController(), sender: self) }
            func settings() { present(UIHostingController(rootView: SettingsView())) }
        }""")
    (tmp_path / "ArticleViewController.swift").write_text(
        "class ArticleViewController: BaseViewController {}")
    (tmp_path / "BaseViewController.swift").write_text(
        "class BaseViewController: UIViewController {}")
    (tmp_path / "SettingsView.swift").write_text("struct SettingsView: View {}")
    (tmp_path / "LoginViewController.swift").write_text(
        "class LoginViewController: UIViewController {}")
    source = analyze(demo_app(), Platform.IOS, tmp_path)
    kinds = {s.name: s.kind for s in source.screens}
    assert kinds == {"HomeViewController": "view_controller",
                     "ArticleViewController": "view_controller",
                     "SettingsView": "swiftui", "LoginViewController": "view_controller"}
    assert ("HomeViewController", "ArticleViewController") in {(p.src, p.dst)
                                                              for p in source.paths}
    assert source.start == "HomeViewController"
    assert next(s for s in source.screens if s.name.startswith("Login")).scope is Scope.SIGN_IN


def test_compose_navigation_destinations_and_paths(tmp_path: Path) -> None:
    main = tmp_path / "src/main"
    main.mkdir(parents=True)
    (main / "AndroidManifest.xml").write_text(MANIFEST.replace(
        '<activity android:name=".ArticleActivity" />', ""))
    (main / "MainActivity.kt").write_text("class MainActivity : ComponentActivity()")
    (main / "Nav.kt").write_text("""
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = HomeRoute) {
                composable<HomeRoute> { Home(onOpen = { nav.navigate(DetailRoute) }) }
                composable<DetailRoute> { Detail() }
            }
        }""")
    source = analyze(demo_app(framework="compose-multiplatform"), Platform.ANDROID, tmp_path)
    paths = {(p.src, p.dst) for p in source.paths}
    assert ("HomeRoute", "DetailRoute") in paths
    assert ("MainActivity", "HomeRoute") in paths       # the activity hosts the graph
    assert {s.name: s.kind for s in source.screens}["DetailRoute"] == "compose"


def test_frameworks_no_reader_counts_on_a_platform_are_said_so(android_root: Path) -> None:
    source = analyze(demo_app(framework="uikit"), Platform.ANDROID, android_root)
    assert source.screens == []
    assert any("no reader counts uikit screens" in note for note in source.notes)


def test_a_react_native_app_without_javascript_says_so(android_root: Path) -> None:
    source = analyze(demo_app(framework="react-native"), Platform.ANDROID, android_root)
    assert source.screens == []
    assert any("no JavaScript or TypeScript code found" in note for note in source.notes)


@pytest.mark.parametrize(("framework", "platform", "toolkits"), [
    (Framework.NATIVE, Platform.ANDROID, ["views", "compose"]),
    (Framework.NATIVE, Platform.IOS, ["uikit", "swiftui"]),
    (Framework.NATIVE_VIEWS, Platform.ANDROID, ["views"]),
    (Framework.NATIVE_COMPOSE, Platform.ANDROID, ["compose"]),
    (Framework.SWIFTUI, Platform.IOS, ["swiftui"]),
    (Framework.FLUTTER, Platform.IOS, ["flutter"]),
    (Framework.REACT_NATIVE, Platform.ANDROID, ["react-native"]),
    (Framework.UIKIT, Platform.ANDROID, []),
])
def test_an_apps_framework_picks_its_toolkit_readers(
        framework: Framework, platform: Platform, toolkits: list[str]) -> None:
    assert [r.toolkit for r in readers_for(framework, platform)] == toolkits


def test_a_compose_only_app_opens_on_its_start_destination(tmp_path: Path) -> None:
    (tmp_path / "Nav.kt").write_text("""
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = HomeRoute) {
                composable<HomeRoute> { Home(onOpen = { nav.navigate(DetailRoute) }) }
                composable<DetailRoute> { Detail() }
            }
        }""")
    source = analyze(demo_app(framework="native-compose"), Platform.ANDROID, tmp_path)
    assert source.start == "HomeRoute"
    assert {(p.src, p.dst) for p in source.paths} == {("HomeRoute", "DetailRoute")}


def test_a_view_controller_opens_a_swiftui_view_and_back(tmp_path: Path) -> None:
    (tmp_path / "Screens.swift").write_text("""
        final class ListViewController: UIViewController {
            func open() { present(UIHostingController(rootView: DetailView()), animated: true) }
        }
        struct DetailView: View {
            var body: some View { Button("Back") { ListViewController.show() } }
        }""")
    source = analyze(demo_app(), Platform.IOS, tmp_path)
    assert {s.name: s.kind for s in source.screens} == {
        "ListViewController": "view_controller", "DetailView": "swiftui"}
    assert {(p.src, p.dst) for p in source.paths} == {
        ("ListViewController", "DetailView"), ("DetailView", "ListViewController")}


def test_comments_are_blanked_but_strings_and_line_numbers_are_kept() -> None:
    code = 'val url = "https://example.org" // gone\n/* two\nlines */ val x = 1\n'
    cleaned = strip_comments(code)
    assert '"https://example.org"' in cleaned
    assert "gone" not in cleaned
    assert "two" not in cleaned
    assert cleaned.count("\n") == code.count("\n")


def test_the_tag_matching_the_installed_version_is_chosen() -> None:
    tags = ["r/50619-r-2026-11-18", "r/50619-r-2026-11-18-fdroid", "v2.7", "v2.7.1"]
    assert match_tag(tags, "50619-r-2026-11-18") == "r/50619-r-2026-11-18"
    assert match_tag(tags, "2.7") == "v2.7"
    assert match_tag(tags, "9.9") is None
    assert match_tag(tags, "") is None


def test_screens_only_reached_past_a_safety_limit_are_out_of_scope(android_root: Path) -> None:
    """No walk pays, donates or publishes, so those screens cannot count against coverage."""
    source = analyze(demo_app(), Platform.ANDROID, android_root)
    by_name = {s.name: s for s in source.screens}
    for name in ("DonateActivity", "GooglePayActivity", "EditSuccessActivity"):
        assert by_name[name].scope is Scope.SAFETY, name
    assert by_name["CardActivity"].scope is Scope.SAFETY             # only way in: Donate
    assert "every way in" in by_name["CardActivity"].why
    assert by_name["DisplaySettingsActivity"].scope is Scope.IN      # "Display" is not "pay"
    into_donate = next(p for p in source.paths if p.dst == "DonateActivity")
    assert into_donate.scope is Scope.SAFETY


@pytest.mark.parametrize(("name", "words"), [
    ("DescriptionEditSuccessActivity", "description edit success activity"),
    ("URLPayView", "url pay view"),
    ("checkout_screen", "checkout screen"),
    ("ThankYouViewController", "thank you view controller"),
])
def test_class_names_are_read_word_by_word(name: str, words: str) -> None:
    assert name_words(name) == words


@pytest.mark.parametrize("name", [
    "PaymentViewController", "CheckoutView", "PurchaseFlowFragment", "BillingActivity",
    "OrderConfirmationScreen", "ReceiptViewController", "ThankYouView",
])
def test_paying_and_finished_transaction_screens_on_any_platform(name: str) -> None:
    assert SAFETY_WORDS.search(name_words(name))


@pytest.mark.parametrize("name", [
    "DisplayActivity", "PayloadInspector", "RepaymentHistory", "SettingsView",
    "DonationReminderActivity", "SubscriptionsView", "PremiumView",
])
def test_screens_one_can_look_at_without_paying_stay_in_scope(name: str) -> None:
    assert not SAFETY_WORDS.search(name_words(name))


def test_an_activity_written_on_one_line_does_not_swallow_the_launcher(tmp_path: Path) -> None:
    main = tmp_path / "src/main"
    main.mkdir(parents=True)
    (main / "AndroidManifest.xml").write_text("""<manifest><application>
      <activity android:name=".SplashActivity" />
      <activity android:name=".MainActivity" android:label="a > b"><intent-filter>
        <category android:name="android.intent.category.LAUNCHER" /></intent-filter></activity>
    </application></manifest>""")
    assert android.launcher(tmp_path) == "MainActivity"


@pytest.mark.parametrize(("name", "scope"), [
    ("LoginActivity", Scope.SIGN_IN), ("LogInFragment", Scope.SIGN_IN),
    ("SignupFragment", Scope.SIGN_IN), ("AuthenticatorActivity", Scope.SIGN_IN),
    ("DebugMenuFragment", Scope.INTERNAL), ("AppLogActivity", Scope.INTERNAL),
    ("DialogInfoFragment", Scope.IN),          # "dialog info", not "log in"
    ("CatalogInspectFragment", Scope.IN),
    ("AppLogoFragment", Scope.IN),             # "app logo", not "app log"
    ("BlogIndexActivity", Scope.IN),
])
def test_sign_in_and_internal_names_are_read_word_by_word(name: str, scope: Scope) -> None:
    words = name_words(name)
    found = (Scope.SIGN_IN if SIGN_IN_WORDS.search(words)
             else Scope.INTERNAL if INTERNAL_WORDS.search(words) else Scope.IN)
    assert found is scope


def test_a_screen_others_extend_is_still_a_screen_when_it_is_made_itself(
        android_root: Path) -> None:
    java = android_root / "app/src/main/java"
    (java / "ListFragment.kt").write_text("open class ListFragment(val n: Int = 0) : Fragment()")
    (java / "SavedListFragment.kt").write_text("class SavedListFragment : ListFragment()")
    (java / "PagerFragment.kt").write_text("open class PagerFragment : Fragment()")
    (java / "TabsFragment.kt").write_text("class TabsFragment : PagerFragment()")
    (java / "Opener.kt").write_text("fun open(a: Any) = show(a, ListFragment(2))")
    names = {s.name for s in analyze(demo_app(), Platform.ANDROID, android_root).screens}
    assert {"ListFragment", "SavedListFragment", "TabsFragment"} <= names
    assert "PagerFragment" not in names        # only ever a superclass


def test_a_package_named_like_a_tooling_folder_is_still_the_apps_code(
        android_root: Path) -> None:
    code = android_root / "app/src/main/java/com/acme/docs"
    code.mkdir(parents=True)
    (code / "DocsFragment.kt").write_text("class DocsFragment : Fragment()")
    tests = android_root / "app/src/test/java/com/acme"
    tests.mkdir(parents=True)
    (tests / "ProbeFragment.kt").write_text("class ProbeFragment : Fragment()")
    names = {s.name for s in analyze(demo_app(), Platform.ANDROID, android_root).screens}
    assert "DocsFragment" in names
    assert "ProbeFragment" not in names


def test_compose_destinations_are_counted_but_left_out_of_coverage(tmp_path: Path) -> None:
    main = tmp_path / "src/main"
    main.mkdir(parents=True)
    (main / "AndroidManifest.xml").write_text(MANIFEST)
    (main / "MainActivity.kt").write_text("class MainActivity : ComponentActivity()")
    (main / "Nav.kt").write_text("""
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = HomeRoute) {
                composable<HomeRoute> { Home(onOpen = { nav.navigate(DetailRoute) }) }
                composable<DetailRoute> { Detail() }
            }
        }""")
    source = analyze(demo_app(framework="compose-multiplatform"), Platform.ANDROID, tmp_path)
    scopes = {s.name: s.scope for s in source.screens}
    assert scopes["HomeRoute"] is Scope.UNSEEN
    assert scopes["DetailRoute"] is Scope.UNSEEN
    assert scopes["MainActivity"] is Scope.IN
    assert source.summary()["screens_unseen"] == 2
    assert all(p.scope is Scope.UNSEEN for p in source.paths if "Route" in p.src + p.dst)
    assert any("left out of coverage" in note for note in source.notes)


STRINGS = """<resources>
    <string name="settings_title">Settings</string>
    <string name="theme_label">App theme</string>
    <string name="home_hint">Search  stops\\'n routes</string>
    <string name="shared_ok">Okay then</string>
    <string name="greeting">Hello %1$s</string>
    <string name="units_metric">Metric units</string>
</resources>"""
ARRAYS = """<resources>
    <string-array name="units"><item>@string/units_metric</item></string-array>
</resources>"""


def worded_app(tmp_path: Path) -> Path:
    main = tmp_path / "src/main"
    (main / "res/values").mkdir(parents=True)
    (main / "res/values/strings.xml").write_text(STRINGS)
    (main / "res/values/arrays.xml").write_text(ARRAYS)
    (main / "AndroidManifest.xml").write_text(MANIFEST)
    (main / "MainActivity.kt").write_text("""
        class MainActivity : ComponentActivity() {
            fun onCreate() { setContent { Graph(nav) } ; drawer() }
            fun drawer() { Text(stringResource(R.string.settings_title)) }
        }""")
    (main / "Nav.kt").write_text("""
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = HomeRoute) {
                composable<HomeRoute> { HomeScreen(onOpen = { nav.navigate(SettingsRoute) }) }
                composable<SettingsRoute> { SettingsScreen() }
                composable<EmptyRoute> { Box() }
            }
        }""")
    (main / "Home.kt").write_text("""
        @Composable
        fun HomeScreen(onOpen: () -> Unit) {
            TextField(placeholder = { Text(stringResource(R.string.home_hint)) })
            IconButton(onClick = onOpen) { Icon(contentDescription = "Open settings") }
            Button { Text(stringResource(R.string.shared_ok)) }
            val key = "home.lastTab"
        }""")
    (main / "Settings.kt").write_text("""
        @Composable
        fun SettingsScreen() {
            TopBar(title = stringResource(R.string.settings_title))
            Row { Text(stringResource(R.string.theme_label)) }
            Text(stringResource(R.string.greeting, name))
            Picker(stringArrayResource(R.array.units))
            Button { Text(stringResource(R.string.shared_ok)) }
        }

        @Preview
        @Composable
        private fun SettingsPreview() { Text(stringResource(R.string.home_hint)) }""")
    return tmp_path


def test_each_compose_destination_keeps_only_the_words_it_alone_draws(tmp_path: Path) -> None:
    words = destination_texts(worded_app(tmp_path))
    # "Settings" is drawn by the activity's drawer too, "Okay then" by both screens, and a
    # placeholder string or a key is not words; a preview never runs
    assert words == {"HomeRoute": ["Open settings", "Search stops'n routes"],
                     "SettingsRoute": ["App theme", "Metric units"]}


def test_a_compose_destination_with_words_of_its_own_counts_for_coverage(
        tmp_path: Path) -> None:
    source = analyze(demo_app(framework="compose-multiplatform"), Platform.ANDROID,
                     worded_app(tmp_path))
    screens = {s.name: s for s in source.screens}
    assert screens["HomeRoute"].scope is Scope.IN
    assert screens["SettingsRoute"].texts == ["App theme", "Metric units"]
    assert screens["EmptyRoute"].scope in (Scope.UNSEEN, Scope.UNLINKED)
    assert SourceMap.from_dict(source.to_dict()).screens == source.screens


@pytest.mark.parametrize("repo", ["-upload-pack=touch /tmp/x", "--help",
                                  "ext::sh -c 'curl http://example.org/x'"])
def test_a_repository_address_git_could_read_as_a_command_is_refused(repo: str) -> None:
    with pytest.raises(ConfigError):
        checkout.clone_url(repo)


def fake_git(monkeypatch: pytest.MonkeyPatch, here: str, remote: str) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def git(*args: str, cwd: Path | None = None) -> str:
        calls.append(args)
        if args[:2] == ("tag", "--points-at"):
            return here
        if args[0] == "ls-remote":
            return remote
        if args[:2] == ("rev-parse", "--show-toplevel"):
            return f"{cwd}\n"
        if args[:2] == ("remote", "get-url"):
            return "https://github.com/x/y.git\n"
        return "abc123\n" if args[0] == "rev-parse" else ""

    monkeypatch.setattr(checkout, "git", git)
    return calls


REMOTE = "1\trefs/tags/r/2.7.50500\n2\trefs/tags/r/2.7.50600\n"


def test_an_existing_clone_is_moved_to_the_version_asked_for(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "README").write_text("a clone")
    calls = fake_git(monkeypatch, here="r/2.7.50500\n", remote=REMOTE)
    assert checkout.ensure_checkout("x/y", tmp_path, "2.7.50600") == tmp_path
    assert ("checkout", "-q", "--detach", "refs/tags/r/2.7.50600") in calls
    assert ("ls-remote", "--tags", "--", "https://github.com/x/y.git") in calls
    calls.clear()
    assert checkout.ensure_checkout("x/y", tmp_path, "2.7.50500") == tmp_path
    assert not any(c[0] in ("fetch", "checkout") for c in calls)     # already there


def test_a_version_no_tag_matches_is_said_not_passed_over(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture) -> None:
    (tmp_path / "README").write_text("a clone")
    calls = fake_git(monkeypatch, here="", remote=REMOTE)
    with caplog.at_level("WARNING"):
        assert checkout.ensure_checkout("x/y", tmp_path, "9.9.9") == tmp_path
    assert "no tag" in caplog.text
    assert "9.9.9" in caplog.text
    assert not any(c[0] == "checkout" for c in calls)
    caplog.clear()
    fresh = tmp_path / "new"
    with caplog.at_level("WARNING"):
        checkout.ensure_checkout("x/y", fresh, "9.9.9")
    assert "default branch" in caplog.text
    assert ("clone", "-q", "--depth", "1", "--", "https://github.com/x/y.git", str(fresh)) in calls


def small_app(tmp_path: Path, manifest: str, code: dict[str, str]) -> Path:
    main = tmp_path / "src/main"
    main.mkdir(parents=True)
    (main / "AndroidManifest.xml").write_text(manifest)
    for name, text in code.items():
        (main / name).write_text(text)
    return tmp_path


def test_the_start_screen_stays_in_scope_when_only_sign_in_screens_open_it(
        tmp_path: Path) -> None:
    """Launching the app reaches its start screen, whatever else in the code leads to it."""
    root = small_app(tmp_path, """<manifest><application>
      <activity android:name=".MainActivity"><intent-filter>
        <category android:name="android.intent.category.LAUNCHER" /></intent-filter></activity>
      <activity android:name=".LoginActivity" />
      <activity android:name=".ArticleActivity" />
    </application></manifest>""", {
        "MainActivity.kt": """
        class MainActivity : AppCompatActivity() {
            fun read() { startActivity(ArticleActivity.newIntent(this)) }
            fun login() { startActivity(LoginActivity.newIntent(this)) }
        }""",
        "LoginActivity.kt": """
        class LoginActivity : AppCompatActivity() {
            fun done() { startActivity(MainActivity.newIntent(this)) }
        }""",
        "ArticleActivity.kt": "class ArticleActivity : AppCompatActivity()"})
    scopes = {s.name: s.scope for s in analyze(demo_app(), Platform.ANDROID, root).screens}
    assert scopes == {"MainActivity": Scope.IN, "ArticleActivity": Scope.IN,
                      "LoginActivity": Scope.SIGN_IN}


def test_a_lambda_type_in_a_kotlin_constructor_does_not_hide_the_superclass(
        tmp_path: Path) -> None:
    root = small_app(tmp_path, "<manifest><application /></manifest>", {"Screens.kt": """
        class PickerFragment(private val onPick: (Int) -> Unit) : Fragment()
        class ItemsFragment<T : Any>(val items: List<T>, val map: Map<String, List<Int>>) :
            Fragment()
        class TwoFragment(val a: () -> Unit, val b: (String) -> Boolean) : DialogFragment(), Cb
        """})
    kinds = {s.name: s.kind for s in analyze(demo_app(), Platform.ANDROID, root).screens}
    assert kinds == {"PickerFragment": "fragment", "ItemsFragment": "fragment",
                     "TwoFragment": "dialog"}


def test_a_manifest_activity_with_a_library_superclass_is_still_a_screen(
        tmp_path: Path) -> None:
    root = small_app(tmp_path, """<manifest><application>
      <activity android:name=".MainActivity" />
      <activity android:name=".SettingsActivity" />
    </application></manifest>""", {
        "MainActivity.kt": "class MainActivity : DaggerAppCompatActivity()",
        "SettingsActivity.kt": "class SettingsActivity : AppCompatActivity()"})
    source = analyze(demo_app(), Platform.ANDROID, root)
    assert {s.name: s.kind for s in source.screens} == {
        "MainActivity": "activity", "SettingsActivity": "activity"}
    assert any("MainActivity" in note and "DaggerAppCompatActivity" in note
               for note in source.notes)


def test_an_activity_alias_is_not_read_as_an_activity(tmp_path: Path) -> None:
    root = small_app(tmp_path, """<manifest><application>
      <activity-alias android:name=".ShareShortcut" android:targetActivity=".ShareActivity">
        <intent-filter><action android:name="android.intent.action.SEND" /></intent-filter>
      </activity-alias>
      <activity android:name=".MainActivity"><intent-filter>
        <category android:name="android.intent.category.LAUNCHER" /></intent-filter></activity>
    </application></manifest>""", {})
    assert android.launcher(root) == "MainActivity"
    assert android.manifest_activities(root) == {"MainActivity"}


def test_an_alias_that_is_the_launcher_names_its_target(tmp_path: Path) -> None:
    root = small_app(tmp_path, """<manifest><application>
      <activity android:name=".MainActivity" />
      <activity-alias android:name=".Launcher" android:targetActivity=".MainActivity">
        <intent-filter><category android:name="android.intent.category.LAUNCHER" />
        </intent-filter></activity-alias>
      <activity android:name=".OtherActivity"></activity>
    </application></manifest>""", {})
    assert android.launcher(root) == "MainActivity"


def test_an_annotated_class_on_one_line_is_read(tmp_path: Path) -> None:
    root = small_app(tmp_path, "<manifest><application /></manifest>", {"Screens.kt": """
        @AndroidEntryPoint class FeedFragment : Fragment()
        @AndroidEntryPoint @Suppress("unused") internal class TabFragment : Fragment()
        @OptIn(ExperimentalFoo::class) abstract class BaseScreenFragment : Fragment()
        """})
    names = {s.name for s in analyze(demo_app(), Platform.ANDROID, root).screens}
    assert names == {"FeedFragment", "TabFragment"}       # the abstract one is a base class


def test_compose_destinations_named_by_a_route_property_are_counted(tmp_path: Path) -> None:
    root = small_app(tmp_path, MANIFEST, {
        "MainActivity.kt": "class MainActivity : ComponentActivity()",
        "Nav.kt": """
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = Screen.Home.route) {
                composable(Screen.Home.route) {
                    Home(onOpen = { nav.navigate(Screen.Detail.route) })
                }
                composable(route = Screen.Detail.route) { Detail() }
            }
        }"""})
    source = analyze(demo_app(framework="compose-multiplatform"), Platform.ANDROID, root)
    kinds = {s.name: s.kind for s in source.screens}
    assert (kinds.get("Home"), kinds.get("Detail")) == ("compose", "compose")
    paths = {(p.src, p.dst) for p in source.paths}
    assert ("Home", "Detail") in paths
    assert ("MainActivity", "Home") in paths


ONE_ACTIVITY = """<manifest><application>
  <activity android:name=".MainActivity"><intent-filter>
    <category android:name="android.intent.category.LAUNCHER" /></intent-filter></activity>
</application></manifest>"""


def compose_paths(tmp_path: Path, code: dict[str, str]) -> set[tuple[str, str]]:
    root = small_app(tmp_path, ONE_ACTIVITY,
                     {"MainActivity.kt": "class MainActivity : ComponentActivity()", **code})
    source = analyze(demo_app(framework="compose-multiplatform"), Platform.ANDROID, root)
    return {(p.src, p.dst) for p in source.paths}


def test_a_wrapper_handed_the_route_is_read_as_navigating(tmp_path: Path) -> None:
    paths = compose_paths(tmp_path, {
        "Nav.kt": """
        fun NavController.goFromHome(route: String) = navigate(route) {
            launchSingleTop = true
        }
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = Routes.HOME) {
                composable(Routes.HOME) {
                    fun row(route: String, label: Int) { nav.goFromHome(route) }
                    Home(onSettings = { row(Routes.SETTINGS, 1) },
                         onSearch = { nav.goFromHome(route = Routes.search(it)) })
                }
                composable(Routes.SETTINGS) { Settings() }
                composable(Routes.SEARCH) { Search() }
            }
        }"""})
    assert {("HOME", "SETTINGS"), ("HOME", "SEARCH")} <= paths


def test_a_screen_function_or_extension_that_navigates_counts_where_it_is_called(
        tmp_path: Path) -> None:
    """The navigate() call sits in a function the destination calls, not in the
    destination's own block: it belongs to the destination that calls it."""
    paths = compose_paths(tmp_path, {
        "Ext.kt": "fun NavController.showDetail(id: String) = navigate(Routes.detail(id))",
        "Nav.kt": """
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = Routes.HOME) {
                composable(Routes.HOME) { Home(onOpen = { nav.showDetail(it) }) }
                composable(Routes.LIST) { ListBoard(nav) }
                composable(Routes.DETAIL) { Detail() }
                composable(Routes.ABOUT) { About() }
            }
        }
        @Composable
        private fun ListBoard(nav: NavController) {
            Button(onClick = { nav.navigate(Routes.ABOUT) })
        }"""})
    assert ("HOME", "DETAIL") in paths
    assert ("LIST", "ABOUT") in paths
    assert ("HOME", "ABOUT") not in paths     # not taken for the start's


def test_a_route_put_in_an_intent_by_a_launcher_object_is_a_way_in(tmp_path: Path) -> None:
    """`Launcher.open(context)` builds an Intent to the host activity that carries the
    route; the call is matched to the object's own function, overloads and all, though
    another file declares a function of the same name."""
    paths = compose_paths(tmp_path, {
        "Host.kt": """
        object Host {
            fun navIntent(context: Context, route: String): Intent =
                Intent(context, MainActivity::class.java).putExtra(EXTRA_NAV_ROUTE, route)
        }""",
        "Launcher.kt": """
        object ReportLauncher {
            fun open(context: Context) { open(context, 0.0) }
            fun open(context: Context, lat: Double) {
                context.startActivity(Host.navIntent(context, Routes.report(lat)))
            }
        }""",
        "Other.kt": "class Player { fun open(context: Context) { play() } }",
        "Nav.kt": """
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = Routes.HOME) {
                composable(Routes.HOME) { Home(onReport = { ReportLauncher.open(context) }) }
                composable(Routes.REPORT) { Report() }
            }
        }"""})
    assert ("HOME", "REPORT") in paths


def test_a_function_that_builds_part_of_the_graph_opens_nothing_by_itself(
        tmp_path: Path) -> None:
    paths = compose_paths(tmp_path, {
        "Settings.kt": """
        fun NavGraphBuilder.settingsGraph(nav: NavController) {
            composable(Routes.SETTINGS) { Settings(onAbout = { nav.navigate(Routes.ABOUT) }) }
            composable(Routes.ABOUT) { About() }
        }""",
        "Nav.kt": """
        fun Graph(nav: NavController) {
            NavHost(nav, startDestination = Routes.HOME) {
                composable(Routes.HOME) { Home() }
                settingsGraph(nav)
            }
        }"""})
    assert ("SETTINGS", "ABOUT") in paths
    assert ("HOME", "ABOUT") not in paths


def test_a_version_is_not_matched_to_a_longer_one_or_a_beta_when_its_own_tag_is_there() -> None:
    assert match_tag(["7.5.1", "7.5.10", "7.6"], "7.5") is None
    assert match_tag(["7.5.1", "7.5", "7.5.10"], "7.5") == "7.5"
    assert match_tag(["7.5-beta", "release/7.5"], "7.5") == "release/7.5"
    assert match_tag(["app-7.5-fdroid"], "7.5") == "app-7.5-fdroid"
