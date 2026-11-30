"""Stage 2 for Flutter: screens, paths and each screen's own words read from a small
made-up app's Dart code."""

import json
from pathlib import Path

import pytest

from journey.catalog import App, Framework, Platform
from journey.source import Scope, analyze
from journey.source.code import strip_comments
from journey.source.lang import dart

ROUTER = """
import 'package:go_router/go_router.dart';

class _Paths {
  static const String HOME = '/';
  static const String SEARCH = '_search';
  static const String GUIDES = '_guides';
  static const String NOVA = '_nova';
}

class AppRoutes {
  static String SEARCH({bool fast = false}) => '/${_Paths.SEARCH}?fast=$fast';
  static String get NOVA => '/${_Paths.GUIDES}/${_Paths.NOVA}';
}

final GoRouter router = GoRouter(
  routes: <GoRoute>[
    GoRoute(
      path: _Paths.HOME,
      builder: (BuildContext context, GoRouterState state) => const HomePage(),
      routes: <GoRoute>[
        GoRoute(
          path: _Paths.SEARCH,
          builder: (_, __) => Provider<int>(create: (_) => 1, child: const SearchPage()),
        ),
        GoRoute(
          path: _Paths.GUIDES,
          routes: <GoRoute>[
            GoRoute(path: _Paths.NOVA, builder: (_, __) => const NovaGuide()),
          ],
        ),
        GoRoute(path: 'settings', name: 'settings', builder: (_, __) => const SettingsPage()),
      ],
    ),
  ],
);
"""

HOME = """
class HomePage extends StatefulWidget {
  const HomePage({super.key});

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  @override
  Widget build(BuildContext context) {
    final AppLocalizations appLocalizations = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(appLocalizations.home_title)),
      body: Column(children: <Widget>[
        const SearchBox(),
        Text('Scan a barcode'),
        Text(appLocalizations.shared_ok),
        IconButton(tooltip: 'Open the guide', onPressed: () => context.push(AppRoutes.NOVA)),
        TextButton(onPressed: () => _openAbout(context), child: Text('About')),
        TextButton(onPressed: () => context.goNamed('settings'), child: Text('Settings')),
      ]),
    );
  }

  void _openAbout(BuildContext context) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (BuildContext context) => const AboutPage()),
    );
  }
}

class SearchBox extends StatelessWidget {
  const SearchBox({super.key});

  @override
  Widget build(BuildContext context) =>
      InkWell(onTap: () => AppNavigator.of(context).push(AppRoutes.SEARCH(fast: true)),
              child: Text('Search for a product'));
}
"""

PAGES = """
class SearchPage extends StatelessWidget {
  const SearchPage({super.key});

  @override
  Widget build(BuildContext context) => Column(children: <Widget>[
        Text(AppLocalizations.of(context).search_hint),
        Text(AppLocalizations.of(context).shared_ok),
        Text(AppLocalizations.of(context).greeting),
        TextButton(onPressed: () => context.go('/settings'), child: Text('Go to {place}')),
      ]);
}

class SettingsPage extends StatelessWidget {
  const SettingsPage({super.key});

  @override
  Widget build(BuildContext context) => ListTile(title: Text('Dark theme'),
      onTap: () => showDialog(context: context, builder: (_) => const AboutPage()));
}

class NovaGuide extends StatelessWidget {
  const NovaGuide({super.key});

  @override
  Widget build(BuildContext context) => const Icon(Icons.eco);
}

class AboutPage extends StatelessWidget {
  const AboutPage({super.key});

  @override
  Widget build(BuildContext context) => Text('Made by volunteers');
}

class ForgottenPage extends StatelessWidget {
  const ForgottenPage({super.key});

  @override
  Widget build(BuildContext context) =>
      TextButton(onPressed: () => Navigator.push(context, someRoute), child: Text('Nowhere'));
}

void openForgotten(BuildContext context) => Navigator.of(context).push(
    CupertinoPageRoute<void>(builder: (_) => const ForgottenPage()));
"""

ARB = {"@@locale": "en", "home_title": "Food scanner", "shared_ok": "Okay then",
       "search_hint": "Type a product name", "greeting": "Hello {name}",
       "@greeting": {"placeholders": {"name": {}}}}


def flutter_app() -> App:
    return App(id="food", name="Food", kind="food", framework=Framework.FLUTTER,
               account="optional", android_package="org.example.food",
               ios_bundle="org.example.food", android_repo="x/y", ios_repo="x/y")


@pytest.fixture
def dart_root(tmp_path: Path) -> Path:
    lib = tmp_path / "lib"
    (lib / "l10n").mkdir(parents=True)
    (lib / "router.dart").write_text(ROUTER)
    (lib / "home.dart").write_text(HOME)
    (lib / "pages.dart").write_text(PAGES)
    (lib / "l10n" / "app_en.arb").write_text(json.dumps(ARB))
    (tmp_path / "l10n.yaml").write_text("arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n")
    (tmp_path / "test").mkdir()
    (tmp_path / "test" / "fake_page.dart").write_text(
        "class FakePage extends StatelessWidget {}\nfinal r = MaterialPageRoute("
        "builder: (_) => FakePage());")
    return tmp_path


def test_widgets_shown_as_routes_are_the_screens(dart_root: Path) -> None:
    source = analyze(flutter_app(), Platform.ANDROID, dart_root)
    # GoRoutes (a provider around SearchPage is a frame, not the screen), a page route
    # pushed from a function, and one pushed from code no screen runs; not test code, and
    # not a dialog
    assert [s.name for s in source.screens] == [
        "AboutPage", "ForgottenPage", "HomePage", "NovaGuide", "SearchPage", "SettingsPage"]
    assert {s.kind for s in source.screens} == {"flutter"}
    assert source.start == "HomePage"                   # the "/" route


def test_navigation_in_a_screens_code_is_a_path(dart_root: Path) -> None:
    source = analyze(flutter_app(), Platform.ANDROID, dart_root)
    paths = {(p.src, p.dst) for p in source.paths}
    assert paths == {
        ("HomePage", "NovaGuide"),       # a getter naming the route's path constants
        ("HomePage", "AboutPage"),       # a page route in a method of the State class
        ("HomePage", "SettingsPage"),    # by the route's name
        ("HomePage", "SearchPage"),      # from a widget the screen builds, by a function
        ("SearchPage", "SettingsPage"),  # by the route's path
    }
    sites = {(p.src, p.dst): p.sites for p in source.paths}
    assert sites["HomePage", "SearchPage"] == ["lib/home.dart:38"]


def test_what_the_reader_cannot_read_is_said(dart_root: Path) -> None:
    notes = analyze(flutter_app(), Platform.ANDROID, dart_root).notes
    assert any(n.startswith("1 calls in flutter screens' code") for n in notes)
    assert any(n.startswith("1 flutter dialogs") for n in notes)


def test_each_flutter_screen_keeps_the_words_only_it_draws(dart_root: Path) -> None:
    source = analyze(flutter_app(), Platform.ANDROID, dart_root)
    texts = {s.name: s.texts for s in source.screens}
    # "Okay then" is drawn by two screens; "Hello {name}" and "Go to {place}" have a
    # placeholder; the search box's words belong to the home screen that builds it
    assert texts["HomePage"] == ["About", "Food scanner", "Open the guide", "Scan a barcode",
                                 "Search for a product", "Settings"]
    assert texts["SearchPage"] == ["Type a product name"]
    assert texts["SettingsPage"] == ["Dark theme"]
    scopes = {s.name: s.scope for s in source.screens}
    assert scopes["NovaGuide"] is Scope.UNSEEN          # it draws no words of its own
    assert scopes["ForgottenPage"] is Scope.UNLINKED     # nothing leads to it


def test_a_flutter_app_reads_the_same_for_both_platforms(dart_root: Path) -> None:
    android = analyze(flutter_app(), Platform.ANDROID, dart_root)
    ios = analyze(flutter_app(), Platform.IOS, dart_root)
    assert android.screens == ios.screens
    assert android.paths == ios.paths


def test_a_named_route_table_and_home_are_read(tmp_path: Path) -> None:
    (tmp_path / "main.dart").write_text("""
void main() => runApp(MaterialApp(
      home: const ListPage(),
      routes: <String, WidgetBuilder>{
        '/detail': (BuildContext context) => const DetailPage(),
        Routes.about: (_) => const AboutPage(),
      },
    ));

class Routes { static const String about = '/about'; }

class ListPage extends StatelessWidget {
  @override
  Widget build(BuildContext context) => Column(children: [
        TextButton(onPressed: () => Navigator.pushNamed(context, '/detail'), child: Text('More')),
        TextButton(onPressed: () => Navigator.of(context).pushNamed(Routes.about),
                   child: Text('About us')),
      ]);
}

class DetailPage extends StatelessWidget {}
class AboutPage extends StatelessWidget {}
""")
    source = analyze(flutter_app(), Platform.ANDROID, tmp_path)
    assert source.start == "ListPage"
    assert {(p.src, p.dst) for p in source.paths} == {("ListPage", "DetailPage"),
                                                       ("ListPage", "AboutPage")}


def test_dart_strings_never_open_a_block() -> None:
    text = strip_comments("""
class A extends B with C implements D {
  String f() => 'a { b ${x.y} c';   // { not a block
  void g() { if (x) { h(); } }
}
abstract class E<T extends F> extends G<T> {}
""")
    masked = dart.mask_strings(text)
    assert len(masked) == len(text)
    assert "{ b" not in masked
    assert {c.name: c.supers for c in dart.classes(text, "a.dart")} == {
        "A": ("B", "C"), "E": ("G",)}
    assert {c.name: c.abstract for c in dart.classes(text, "a.dart")}["E"]
    bodies = {s.name: masked[s.start:s.end + 1].strip() for s in dart.functions(text)}
    assert bodies["g"] == "{ if (x) { h(); } }"
    assert bodies["f"].startswith("=>")
    assert "h" not in bodies                            # a call, not a declaration
    (a, _) = dart.class_bodies(text)
    assert masked[a.end] == "}"
    assert "void g()" in masked[a.start:a.end]


def test_two_classes_of_one_name_are_two_screens(tmp_path: Path) -> None:
    lib = tmp_path / "lib"
    for folder, words in (("onboarding", "Pick your diet"), ("settings", "Dark theme")):
        (lib / folder).mkdir(parents=True)
        (lib / folder / "preferences_page.dart").write_text(f"""
class PreferencesPage extends StatelessWidget {{
  @override
  Widget build(BuildContext context) => Text('{words}');
}}
""")
    (lib / "main.dart").write_text("""
import 'package:food/onboarding/preferences_page.dart';

void main() => runApp(MaterialApp(home: const StartPage()));

class StartPage extends StatelessWidget {
  @override
  Widget build(BuildContext context) => TextButton(child: Text('Start'),
      onPressed: () => Navigator.push(context,
          MaterialPageRoute<void>(builder: (_) => PreferencesPage())));
}
""")
    (lib / "tabs.dart").write_text("export 'settings/preferences_page.dart';\n")
    (lib / "menu.dart").write_text("""
import 'tabs.dart';

class MenuPage extends StatelessWidget {
  @override
  Widget build(BuildContext context) => TextButton(child: Text('Open the menu'),
      onPressed: () => Navigator.push(context,
          MaterialPageRoute<void>(builder: (_) => PreferencesPage())));
}

void openMenu(BuildContext context) =>
    Navigator.push(context, MaterialPageRoute<void>(builder: (_) => MenuPage()));
""")
    (lib / "lost.dart").write_text("""
class LostPage extends StatelessWidget {
  @override
  Widget build(BuildContext context) => Column(children: [PreferencesPage()]);
}
""")
    source = analyze(flutter_app(), Platform.ANDROID, tmp_path)
    screens = {s.name: s for s in source.screens}
    # each class is a screen of its own, named after the folder that tells them apart; a
    # use means the class of the same file, an imported one, or one an import exports
    assert {"onboarding/PreferencesPage", "settings/PreferencesPage"} <= set(screens)
    assert screens["onboarding/PreferencesPage"].file == "lib/onboarding/preferences_page.dart"
    assert screens["onboarding/PreferencesPage"].texts == ["Pick your diet"]
    assert screens["settings/PreferencesPage"].texts == ["Dark theme"]
    assert {(p.src, p.dst) for p in source.paths} == {
        ("StartPage", "onboarding/PreferencesPage"), ("MenuPage", "settings/PreferencesPage")}
    # a file that imports neither cannot say which one it means: said, not guessed
    assert any("cannot tell which one is meant (PreferencesPage)" in n for n in source.notes)


def test_a_page_handed_to_a_navigation_wrapper_is_a_screen(tmp_path: Path) -> None:
    (tmp_path / "main.dart").write_text("""
void main() => runApp(MaterialApp(home: const SettingsPage()));

class NavTile extends StatelessWidget {
  const NavTile({required this.title, this.target, this.page});

  final String title;
  final Widget? target;
  final Widget? page;

  @override
  Widget build(BuildContext context) => ListTile(title: Text(title),
      onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
          builder: (BuildContext context) => target ?? page!)));
}

class SettingsPage extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    final Widget later = HelpPage();
    return Column(children: <Widget>[
      Text('All settings'),
      NavTile(title: 'About', target: AboutPage(version: 2)),
      NavTile(title: 'Help', page: later),
    ]);
  }
}

class AboutPage extends StatelessWidget {
  const AboutPage({required this.version});
  final int version;

  @override
  Widget build(BuildContext context) => Text('Made by volunteers');
}

class HelpPage extends StatelessWidget {
  @override
  Widget build(BuildContext context) => Text('Ask a question');
}
""")
    source = analyze(flutter_app(), Platform.ANDROID, tmp_path)
    texts = {s.name: s.texts for s in source.screens}
    # the page handed to the tile is a screen of its own, with its own words, and the
    # screen that builds the tile can open it
    assert texts["AboutPage"] == ["Made by volunteers"]
    assert "Made by volunteers" not in texts["SettingsPage"]
    assert ("SettingsPage", "AboutPage") in {(p.src, p.dst) for p in source.paths}
    assert "NavTile" not in texts
    # a page handed in a variable is not read: counted in the notes
    assert "HelpPage" not in texts
    assert any(n.startswith("1 flutter widgets open the page they are handed (NavTile)")
               for n in source.notes)
    assert any(n.startswith("1 pages handed to such a widget") for n in source.notes)
