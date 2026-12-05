# source/android

The Android readers: activities and fragments (`views.py`), Jetpack Compose destinations
(`compose.py`), each destination's own words (`compose_texts.py`, through
`resources.py`), and the app's own route types (`compose_routes.py`). Code only,
regex-level, nothing built or run.

| Item | What |
|---|---|
| **Takes in** | a folder with the app's Kotlin, Java, manifests and `res/values` |
| **Gives back** | screens (`activity`, `fragment`, `dialog`, `compose`), the paths between them, the start screen, the words only each Compose destination draws, and notes on what it could not read |
| **Uses a model** | no |

## Route types

Many Compose apps keep their screens in a sealed class, interface or enum of routes, often
in shared Kotlin Multiplatform code. A type is a route type when a typed destination names
one of its members (`composable<Route.Home>`), when it is the element type of a back stack
(`backStack: List<Route>`), or when it extends Navigation 3's `NavKey`; its name says
nothing ("Route" is a bus route in a transit app).

- A `when` that maps at least two routes to something they draw (`is Route.Home ->
  HomeScreen()`) is a set of destinations, each branch its block.
- A route value handed on in a destination's code, or in a function it calls by name, is
  a path: `navController.navigate(Route.Detail(id))`, `backStack.add(Route.Item)`,
  `sheetRoute = Route.Map`, `openRoute(Route.Detail(id))`. A function handed on
  (`::onAdd`) counts as a call.
- Reading or comparing a route (`is Route.Home`, `== Route.Home`, `Route.Home::class`,
  `toRoute<Route.Home>()`, a `when` condition) opens nothing, and neither does the start
  route given to `NavHost` or a back stack.
- The start is the graph's `startDestination`, else the first route on the app's back
  stack (`rememberNavBackStack(Route.Home)`).

A route handed on outside every destination's code (a view model reached through an
interface, a deep link) is not a path; the source map's notes count those places.
