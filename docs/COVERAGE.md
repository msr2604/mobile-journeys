# Coverage: what the numbers mean

At the end of a run journey reports two fractions:

- **screens covered** = in-scope screens the explorer reached ÷ in-scope screens in the code
- **paths covered** = in-scope paths the explorer took ÷ in-scope paths in the code

This page says exactly what is counted, so the numbers can be trusted for what they are
and not for more.

The numbers are the app's, not one run's: every walk of its journey list made on the app
version walked last, all together. A short walk of one journey again after a long walk
adds what it reached and takes nothing away. See [All walks together](#all-walks-together).

## When there is no source

Coverage is a share of the screens counted in the app's source code. For an app with no
repository listed there is nothing to measure against, so journey says **"Coverage:
unavailable"** on the dashboard and in `journey status`. It never shows 0% and never leaves
the number out without saying why. Everything else (journeys, walks, accessibility checks)
works the same without source.

## What a screen and a path are

Read from source, without building the app, by one reader for each UI toolkit
(the [mobile-screen-graph](https://github.com/msr2604/mobile-screen-graph) package; the app's `framework` in the catalog picks them):

| Platform | Screens | Paths |
|---|---|---|
| Android | activities declared in a manifest (also one whose base class comes from a library, said in a note); concrete `Fragment` / `DialogFragment` subclasses; Jetpack Compose navigation destinations (`composable<Route>`, `composable("route")`, `composable(Screen.Home.route)`), and the routes of the app's own route type that a `when` maps to what they draw | a line in screen A's code that uses screen B as code (`B(`, `B.`, `B::`); `navigate(X)` or `navigate(X.route)` inside a Compose destination, or in a function it calls (a screen function, a wrapper handed the route, a launcher that puts the route in an Intent); a route value handed on there (`backStack.add(Route.B)`, `openRoute(Route.B(id))`, `sheetRoute = Route.B`) |
| iOS | concrete `UIViewController` subclasses; SwiftUI views used as a screen (hosting root, `NavigationLink`, what a sheet, cover or destination shows, the view each case of the app's route enum shows, the root view of the `@main` App's window); a route case shown by no view of its own (`Route.licenses`) | a line in screen A's code that uses screen B as code; for SwiftUI, screen A's code, with the helper views and once-declared functions it uses, making screen B or handing on a route value whose case shows B (`path.append(.b)`, `NavigationLink(value: Route.b)`, `sheet = .b`) |
| Flutter (both) | widgets shown as routes: `GoRoute` / `GetPage` builders, what `MaterialPageRoute` and other page routes build, named-route tables, `home:`, a page handed to a widget whose page route shows what it is handed; two classes of one name in two files are two screens (`folder/Name`) | a navigation call (`Navigator.push` with a page route; `push`, `go`, `pushNamed`... with a path, a route name or a route constant) in the code screen A runs: its widget and State class, the widgets it builds, the functions it calls |
| React Native (both) | route names tied to a component: React Navigation screens (`<Stack.Screen>`, `createStackNavigator({...})`), react-native-navigation's `registerComponent`, an app's own `Name: { screen: X }` table, and a `switch` over route names the code opens | a call handing a route name on (`navigate('B')`, `push`, an app's own `go('B')`, `dispatch({ routeName: 'B' })`, `{ screen: 'B' }`) in the code screen A runs: its component, what it draws, the helpers it calls; a navigator drawn in A opens its tabs (or a stack's first screen); the code around the top navigator opens from the start screen |

An app's own route type (a sealed class or enum of routes, also in shared Kotlin
Multiplatform code) counts only when the code navigates with it: a typed destination, a
back stack or a navigation path of it, a sheet shown for an optional of it. Its name says
nothing ("Route" is a bus route in a transit app). Reading or comparing a route
(`case .home:`, `is Route.Home`, `== .home`) is not opening it.

Base classes, test code, build output and third-party folders are skipped. Every path keeps
the `file:line` of each place it was seen.

**Only the phone app is counted.** A repository often holds other targets next to the
phone app: a watch, TV or car app, a widget, an App Clip, an app extension. Their screens
are not the phone app's, so they are left out. The rule is by name, and only the top
folder counts: a top folder whose name ends in `watch`, `wear`, `tv`, `automotive`, `car`,
`carplay`, `widget(s)`, `extension(s)` or `clip` (with `kit`, `os`, `app` or `extension`
after it: `wear`, `Acme TV App`, `AcmeWatch`, `WidgetExtension`, `App Clip`) is another
target. A folder further down (`lib/widgets`) is the app's own. The source map's notes name
each folder left out, with the screens found in it when it is read alone (a screen whose
base class is outside that folder is not counted there). If the phone app itself lives in a
folder named like that, point the app's `source_subdir` at it. A target in a folder with
another name (`NotificationContent`) is still counted as the phone app's.

A few more things the count does on purpose:

- A hosting controller and the one SwiftUI view it is declared to show (`class
  SettingsViewController: UIHostingController<SettingsView>`) are one screen, kept under
  the controller's name. A hosting controller that shows whatever view it is handed
  (`class Sheet<Content: View>: UIHostingController<Content>`) is no screen: the view is.
- A Compose destination named by a constant called `ROUTE` or `route` takes the name
  before it (`DetailScreen.ROUTE` is `DetailScreen`). Two destinations declared under one
  name, and two screen classes of one name in two files, are counted once; the notes name
  them.
- A file linked from outside the repository, or larger than 2 MB (made by a tool), is not
  read.

## What is in scope

journey never signs in, so anything behind an account is out of scope, and so is anything a
user cannot reach, or can reach only by a step the guard never takes. Four rules, each writing its reason next to the screen or path
(`source.json`), so a person can check any decision:

1. **Names.** A class name that says sign-in or account (`LoginActivity`) is *sign-in*; one
   that says developer or debug is *internal*; one that says paying or donating
   (`GooglePayActivity`, `CheckoutView`, `DonateDialog`) or names the page shown after a
   transaction went through (`EditSuccessActivity`, `ReceiptViewController`) is *behind a
   safety limit*: the guard never pays, donates or publishes, so no walk can open it.
   Names are read word by word on any platform, so `DisplayActivity` is not "pay", and a
   paywall or plans screen, which one can look at without paying, stays in scope.
2. **Signed-in checks in the code.** A path whose call site sits under a "signed in?"
   condition (or in the `else` of a "not signed in" check) is a sign-in path. The rule
   reads lines, not meaning, so it only rules when the code says it plainly: the check is
   after `if`, `guard` or `while` (or is a branch's condition), it is not mixed with a
   signed-out word, and the branch is clear. It does not decide a line that holds both
   branches (`if (a) x else y`, `a ? x : y`), the `else` of a check joined to other
   conditions with `&&` or `||`, a permission that is "authorized", or a word in a string
   or a comment; such a path stays in scope. It also misses checks it cannot see (an early
   `return`, a name like `isUserLoggedIn`), so some sign-in paths are counted as in scope.
   A screen whose every way in is a sign-in path is a sign-in screen, and one whose every way in is
   past a safety limit (or needs sign-in) is behind a safety limit. Out-of-scope spreads: a path
   from or to an out-of-scope screen is out too. The app's start screen is never ruled out
   this way: launching the app gets there.
3. **Links.** A screen with no in-scope way in from the app's start is *unlinked* and left
   out ("when in doubt, leave it out"). A way in is a path, or a chain through helper
   classes that are not screens (adapters, routers). The rule is skipped, and the report
   says so, when the code graph is too thin to judge.

An app may add reviewed rules of its own in `catalog.toml` (`scope_rule`), each with a
stated reason. Wikipedia has six: five for features that need an account (notifications,
suggested edits, the watchlist and similar) and one for debugging screens.

## How reaching is measured

While the explorer runs, a referee reads which of the app's code screens are showing
(`dumpsys activity top`: the resumed activity and its visible, resumed fragments). Its
readings go to the step log only. The explorer's model never sees them, and never sees the
source map, so the measure cannot leak into the behaviour being measured.

- A screen is **reached** when the referee saw it showing at any step.
- A screen the phone does not name (a Compose destination, a Flutter route) is **seen
  by its own words**: after the walk code compares the step's saved screen (the app's own texts and
  descriptions) with the words only that screen draws, read from source by its toolkit's
  reader (for Compose, the string resources and on-screen literals its code uses, through
  every function it calls; for Flutter and React Native, the literals and translated words
  of all the code it runs; kept only when no other screen and no code outside the screens uses them). One of those words on screen means that screen is showing; none means it is
  not known, and nothing is guessed. The report lists screens seen this way apart
  (`reached_by_text`).

  Text from a server can repeat an app's own words, so the comparison is strict:

  | Rule | Why |
  |---|---|
  | Words match with their case; only runs of spaces do not count | a product's "Nutrient levels" is not the app's heading "Nutrient Levels" |
  | At one step, a screen seen by a single word gives way when another screen is seen by more words | one word beside a screen that shows several of its own is most likely data that happens to match |
  | In the rest of that walk, a word that gave way is not trusted again for its screen | it was seen drawn where its screen was not |
  | The app's start screen neither gives way nor makes another give way | in a toolkit that draws every screen inside one, its frame (a tab bar) stays on screen around the others |
- A path A → B is **covered** when B came on screen right after an action taken while A was
  showing, or B appeared inside A (an activity and the fragment it hosts).

4. **What can be seen on the phone.** Android says which activity and which fragments are
   showing, not which Compose destination or Flutter route; such a screen is seen by its
   own words instead
   (above). One that is otherwise in scope but draws no words of its own is *unseen*: it
   is counted in the source totals and left out of both fractions, because a walk that
   reaches it cannot be told from one that did not.

Screens the explorer reached that the source reader does not know are listed as "unknown",
not counted.

## All walks together

An app is often walked more than once: a long walk, then a short walk of one journey
again. Its coverage is all of those walks together:

- **Which walks count.** Every run of the journey list (`runs/<run>/`, the agent walking
  the journeys) made on the same app version as the newest one. The walks made for modules
  (by ear, dark, another language) and the second pass live in their own folders
  (`walks/<walk>/`) and do not count. A run that stopped early counts for what it saw.
- **Screens.** A screen is reached when any of those walks reached it, by its name or by
  its own words.
- **Paths.** A path is covered when any walk took it. Each walk starts the app afresh, so
  no path runs from the last screen of one walk to the first screen of the next.
- **Where it shows.** The "Screens covered" tile on the dashboard, the report and
  `journey status` show the app's coverage and say "across N walks" when there is more
  than one. A run opened by name (the dashboard's Runs view, `/api/state?run=<run>`) shows
  what that run alone reached, and each run's `coverage.json` is that run's own.

The evidence is the same as for one walk: what the phone said was showing at each step,
never what the agent said.

## Which journeys a change can touch

`journey affected APP` reads the same two records backwards. A changed file is matched to
the screens the source map says are defined in it (`file` of each screen), and a screen to
the journeys whose steps showed it, in the walks that count above. Only the file that
defines a screen is matched, so how much it sees depends on the toolkit:

| Toolkit | A screen's file is | Missed |
|---|---|---|
| Android views | the activity, fragment or dialog class | its layout XML, its view model, adapters and custom views it uses |
| Compose | where the destination is declared (the `NavHost` or route list) | the composable that draws it, when it lives in another file |
| Flutter | the screen's widget class | widgets it builds from other files; screens told apart by words only, so a walk that did not see a screen's words does not tie it to the journey |
| React Native | the component the route names | components it renders from other files; seen by words only, as for Flutter |

A file that defines no known screen (shared code, networking, a view model, a layout, a
string) is always listed, never dropped: it can touch any journey, and this cannot tell
which.

## What the numbers cannot tell you

- **The source reader is regex-level.** It over-counts (a reference that is not
  navigation) and under-counts (navigation built from strings, reflection or XML). Paths
  are the noisier of the two numbers.
- **Some code screens are not reachable in practice** (behind a server switch, a region, a
  date, an experiment). They stay in the denominator, so real coverage of what a user can
  reach is somewhat higher than the number shown.
- **Flutter apps** draw every screen inside one host screen, so, as for Compose, a screen
  is seen by its own words only, and the number is a floor. The Flutter reader is newer
  and noisier than the native ones: a route built at run time, a dialog or a bottom
  sheet, and route tables it does not read (`onGenerateRoute`, AutoRoute) are left out and
  counted in the source map's notes. On Open Food Facts it finds 78 screens and 253
  paths; 58 screens are in scope, 4 unlinked, and 64 draw words of their own. On a
  hand-labelled walk there, 2 of the 110 screens named by their words (not counting the
  start screen around them) were wrong: a settings search that lists another screen's
  entries. Pages a tab shows inside the start screen (not pushed as routes) count as the
  start screen's.
- **React Native apps** draw every screen inside one host screen too, so a screen is seen
  by its own words only and the number is a floor. A route named at run time, deep links,
  web views and Expo Router's file routes are left out and counted in the notes. On
  Joplin it finds 21 screens and 159 paths (a header banner every screen draws opens six
  of them); 16 screens are in scope, none unlinked, and all 21 draw words of their own.
- **Jetpack Compose screens** are told apart by their own words. A destination whose only
  words of its own show in one state (an empty list, an error) is missed when the walk
  saw it in another, so for Compose screens the number is a floor. On OneBusAway's latest
  run, 38 of 52 hand-labelled screenshots were named, every one rightly, and the other 14
  were "not known" (a menu or dialog over the screen, or a list whose words are all the
  user's data); Wikipedia's Compose settings screens were named rightly and no other
  screen was named at all. A destination with no words of its own is left out (rule 4).
- **iOS** is counted from source today; the explorer drives Android, so iOS coverage is not
  measured yet. Each SwiftUI screen already keeps the words only it draws, as no iOS view
  dump names a SwiftUI view; until iOS is walked, one without words of its own is not
  ruled out as unseen. Words written through a generated table (`L10n.title`) are not
  read, so many SwiftUI screens have none yet.
- **App route types** are read where the code builds and hands on route values in a
  screen's own code or what it calls by name. A route pushed from a view model reached
  through an interface, a deep link handler, or a route chosen at run time is not a path;
  the source map's notes count such places. On MBTA Go, Android has 13 screens and 23
  paths (9 and 13 in scope), iOS 15 screens and 29 paths.
- **Coverage is not quality.** Reaching a screen says the agent got there, not that the
  journey through it was the one a user would take. The screenshot strips answer that.
