"""Compose apps whose screens are an app's own route type: a sealed class or enum mapped to
what it draws in a `when` or a typed destination, opened by handing a route value on."""

from pathlib import Path

from journey.catalog import App, Framework, Platform
from journey.source import analyze
from journey.source.android.compose import compose


def app() -> App:
    return App(id="demo", name="Demo", kind="demo", framework=Framework.NATIVE_COMPOSE,
               account="none", android_package="org.demo", ios_bundle="org.demo",
               android_repo="x/y", ios_repo="x/y")


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def paths_of(root: Path) -> set[tuple[str, str]]:
    return {(p.src, p.dst) for p in compose(root)[1]}


def test_a_sealed_route_type_mapped_in_a_when_is_read_as_destinations(tmp_path: Path) -> None:
    write(tmp_path, {
        "shared/src/commonMain/kotlin/Route.kt": """
sealed interface Route {
    data object Home : Route
    data class Detail(val id: String) : Route
    data object Settings : Route
}""",
        "app/src/main/java/App.kt": """
@Composable
fun App() {
    val backStack = remember { mutableStateListOf<Route>(Route.Home) }
    when (val route = backStack.last()) {
        is Route.Home -> HomeScreen(onOpen = { backStack.add(Route.Detail(it)) })
        is Route.Detail -> DetailScreen(route.id, onSettings = { backStack.add(Route.Settings) })
        Route.Settings -> {
            SettingsScreen()
        }
    }
}""",
    })
    dests, paths, start = compose(tmp_path)
    assert [d.name for d in dests] == ["Detail", "Home", "Settings"]
    assert start == "Home"
    assert {(p.src, p.dst) for p in paths} == {("Home", "Detail"), ("Detail", "Settings")}


def test_a_when_that_only_computes_values_is_not_a_screen(tmp_path: Path) -> None:
    write(tmp_path, {"Route.kt": """
sealed class Route {
    data object Home : Route()
    data object Detail : Route()
    val title: String get() = when (this) {
        is Home -> "Home"
        is Detail -> "Detail"
    }
}"""})
    assert compose(tmp_path) == ([], [], "")


def test_a_route_handed_to_a_callback_opens_it_from_the_destination_that_calls(
        tmp_path: Path) -> None:
    write(tmp_path, {
        "Routes.kt": """
@Serializable sealed class SheetRoute {
    @Serializable data object Favorites : SheetRoute()
    @Serializable data object EditFavorites : SheetRoute()
    @Serializable data class StopDetail(val id: String) : SheetRoute()
}""",
        "Sheet.kt": """
@Composable
fun Sheet(navController: NavHostController) {
    NavHost(navController, startDestination = SheetRoute.Favorites) {
        composable<SheetRoute.Favorites> {
            FavoritesPage(openRoute = { navController.navigate(it) })
        }
        composable<SheetRoute.EditFavorites> { EditPage() }
        composable<SheetRoute.StopDetail> { StopPage() }
    }
}""",
        "FavoritesPage.kt": """
@Composable
fun FavoritesPage(openRoute: (SheetRoute) -> Unit) {
    Button(onClick = { openRoute(SheetRoute.EditFavorites) }) { Text("Edit") }
    StopList(onStop = { id -> openRoute(SheetRoute.StopDetail(id)) })
    if (current is SheetRoute.StopDetail || current == SheetRoute.EditFavorites) {
        Log.d("tag", "seen")
    }
}""",
    })
    assert paths_of(tmp_path) == {("Favorites", "EditFavorites"), ("Favorites", "StopDetail")}


def test_a_sheet_route_assigned_to_state_is_a_path(tmp_path: Path) -> None:
    write(tmp_path, {"Nav.kt": """
sealed class Sheet { object Home : Sheet(); object Map : Sheet(); object About : Sheet() }
@Composable
fun Root() {
    var sheet by remember { mutableStateOf<Sheet?>(null) }
    NavHost(nav, startDestination = Sheet.Home) {
        composable<Sheet.Home> { HomeScreen(onMap = { sheet = Sheet.Map }) }
        composable<Sheet.Map> { MapScreen(onAbout = { nav.navigate(Sheet.About) }) }
        composable<Sheet.About> { AboutScreen(same = sheet == Sheet.Map) }
    }
}"""})
    assert paths_of(tmp_path) == {("Home", "Map"), ("Map", "About")}


def test_a_type_named_like_routes_is_not_a_route_type_by_its_name(tmp_path: Path) -> None:
    write(tmp_path, {"Bus.kt": """
sealed class Route { object Red : Route(); object Blue : Route() }
@Composable
fun Line(route: Route) {
    when (route) {
        Route.Red -> RedLine()
        Route.Blue -> BlueLine()
    }
}"""})
    assert compose(tmp_path) == ([], [], "")


def test_route_destinations_count_in_the_whole_source_map(tmp_path: Path) -> None:
    write(tmp_path, {"App.kt": """
sealed interface Screen : NavKey { object List : Screen; object Item : Screen }
@Composable
fun App() {
    val backStack = rememberNavBackStack(Screen.List)
    when (backStack.last()) {
        Screen.List -> ListScreen(onItem = { backStack.add(Screen.Item) })
        Screen.Item -> ItemScreen()
    }
}"""})
    source = analyze(app(), Platform.ANDROID, tmp_path)
    assert source.start == "List"
    assert [(p.src, p.dst) for p in source.paths] == [("List", "Item")]


def test_a_route_handed_on_outside_every_screens_code_is_counted_in_the_notes(
        tmp_path: Path) -> None:
    write(tmp_path, {"Nav.kt": """
sealed class Sheet { object Home : Sheet(); object Map : Sheet() }
@Composable
fun Root() {
    NavHost(nav, startDestination = Sheet.Home) {
        composable<Sheet.Home> { HomeScreen() }
        composable<Sheet.Map> { MapScreen() }
    }
}
class DeepLinks(private val push: (Sheet) -> Unit) {
    val opened = push(Sheet.Map)
}"""})
    notes: list[str] = []
    assert compose(tmp_path, notes)[1] == []
    assert len(notes) == 1
    assert notes[0].startswith("Compose: 1 places hand a route on")
