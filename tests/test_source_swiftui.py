"""SwiftUI apps: the start screen from the `@main` App's window, screens opened by
navigation destinations, sheets, NavigationLink and the app's own route enum, the paths
between them, and the words each screen alone draws."""

import json
from pathlib import Path

from journey.catalog import App, Framework, Platform
from journey.source import analyze
from journey.source.model import SourceMap


def app(framework: Framework = Framework.SWIFTUI) -> App:
    return App(id="demo", name="Demo", kind="demo", framework=framework, account="none",
               android_package="org.demo", ios_bundle="org.demo", android_repo="x/y",
               ios_repo="x/y")


def read(root: Path, files: dict[str, str], framework: Framework = Framework.SWIFTUI,
         ) -> SourceMap:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return analyze(app(framework), Platform.IOS, root)


def paths(source: SourceMap) -> set[tuple[str, str]]:
    return {(p.src, p.dst) for p in source.paths}


MAIN = """
@main
struct DemoApp: App {
    var body: some Scene {
        WindowGroup {
            if testing {
                PreviewHostView()
            } else {
                RootView()
            }
        }
    }
}
struct PreviewHostView: View { var body: some View { Text("Test host") } }
"""

ROUTES = """
enum Route: Hashable {
    case home
    case detail(id: String)
    case settings
    case licenses
}
struct RootView: View {
    @State private var path: [Route] = []
    var body: some View {
        NavigationStack(path: $path) {
            HomeView(path: $path)
                .navigationDestination(for: Route.self) { route in
                    switch route {
                    case .home:
                        HomeView(path: $path)
                    case let .detail(id):
                        DetailView(id: id)
                    case .settings:
                        SettingsView()
                    case .licenses:
                        List { Text("Open source licenses") }
                    }
                }
        }
    }
}
struct HomeView: View {
    @Binding var path: [Route]
    var body: some View {
        Button("Open the first one") { path.append(.detail(id: "1")) }
        if path.last == .settings { Text("Never") }
    }
}
struct DetailView: View {
    let id: String
    var body: some View {
        DetailFooter()
    }
}
struct DetailFooter: View {
    var body: some View {
        NavigationLink(value: Route.settings) { Text("Settings") }
    }
}
struct SettingsView: View {
    var body: some View {
        NavigationLink { AboutView() } label: { Text("About") }
        NavigationLink("Licenses", value: Route.licenses)
    }
}
struct AboutView: View { var body: some View { Text("About this app") } }
"""


def test_the_start_screen_is_what_the_main_apps_window_shows(tmp_path: Path) -> None:
    source = read(tmp_path, {"DemoApp.swift": MAIN, "Routes.swift": ROUTES})
    assert source.start == "RootView"
    assert "PreviewHostView" not in {s.name for s in source.screens}


def test_each_route_case_is_the_screen_its_switch_shows(tmp_path: Path) -> None:
    source = read(tmp_path, {"DemoApp.swift": MAIN, "Routes.swift": ROUTES})
    assert {s.name for s in source.screens} == {
        "RootView", "HomeView", "DetailView", "SettingsView", "AboutView", "Route.licenses"}
    licenses = next(s for s in source.screens if s.name == "Route.licenses")
    case_line = ROUTES.splitlines().index("                    case .licenses:") + 1
    assert (licenses.file, licenses.line) == ("Routes.swift", case_line)


def test_pushing_a_route_or_making_a_screen_is_a_path(tmp_path: Path) -> None:
    source = read(tmp_path, {"DemoApp.swift": MAIN, "Routes.swift": ROUTES})
    assert paths(source) == {
        ("RootView", "HomeView"),                 # the stack's root view
        ("HomeView", "DetailView"),               # path.append(.detail(id:))
        ("DetailView", "SettingsView"),           # NavigationLink(value:) in a helper view
        ("SettingsView", "AboutView"),            # NavigationLink { AboutView() }
        ("SettingsView", "Route.licenses"),       # NavigationLink(_, value:)
    }
    assert all(s.scope.value == "in" for s in source.screens)


def test_a_sheet_shown_for_an_optional_route_and_an_if_case(tmp_path: Path) -> None:
    source = read(tmp_path, {"DemoApp.swift": MAIN, "Root.swift": """
enum Sheet: Identifiable { case share, filters; var id: Self { self } }
struct RootView: View {
    @State private var sheet: Sheet?
    var body: some View {
        Button("Share") { sheet = .share }
            .sheet(item: $sheet) { item in
                if case .filters = item {
                    FiltersView()
                } else {
                    ShareView(onFilters: { sheet = .filters })
                }
            }
            .fullScreenCover(isPresented: $intro) {
                NavigationStack { IntroView() }
            }
    }
}
struct FiltersView: View { var body: some View { Text("Filters") } }
struct ShareView: View { let onFilters: () -> Void; var body: some View { Text("Share") } }
struct IntroView: View { var body: some View { Text("Welcome") } }
"""})
    assert {s.name for s in source.screens} == {"RootView", "FiltersView", "ShareView",
                                                "IntroView"}
    assert paths(source) == {("RootView", "ShareView"), ("RootView", "FiltersView"),
                             ("RootView", "IntroView")}


def test_another_targets_main_app_is_not_the_phone_apps_start(tmp_path: Path) -> None:
    source = read(tmp_path, {
        "Watch App/WatchApp.swift": MAIN.replace("RootView()", "WatchView()"),
        "App/AppDelegate.swift": "@main\nclass AppDelegate: UIResponder, "
                                 "UIApplicationDelegate { let root = RootView() }",
        "App/Root.swift": "struct RootView: View { var body: some View { Text(\"Hi\") } }\n"
                          "struct WatchView: View { var body: some View { Text(\"W\") } }\n"
                          "let host = UIHostingController(rootView: RootView())",
    }, Framework.NATIVE)
    assert source.start == "RootView"


def test_a_screen_keeps_the_words_only_it_draws(tmp_path: Path) -> None:
    strings = {"sourceLanguage": "en", "strings": {
        "detail.title": {"localizations": {"en": {"stringUnit": {"value": "Trip details"}}}},
        "Settings": {}}}
    (tmp_path / "Localizable.xcstrings").write_text(json.dumps(strings))
    source = read(tmp_path, {"DemoApp.swift": MAIN, "Routes.swift": ROUTES.replace(
        "DetailFooter()", 'Text("detail.title")\n        DetailFooter()').replace(
        'Text("About")', 'Text("About")\n        Text("Stop \\\\(id)")')})
    texts = {s.name: s.texts for s in source.screens}
    assert texts["DetailView"] == ["Settings", "Trip details"]
    assert texts["AboutView"] == ["About this app"]
    assert texts["Route.licenses"] == ["Open source licenses"]
    assert texts["SettingsView"] == ["About", "Licenses"]
