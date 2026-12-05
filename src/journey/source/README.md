# source

Stage 2: count the app's screens and the paths between them from its source code. A
measuring stick only: the agent that walks the app never sees it.

| Item | What |
|---|---|
| **Takes in** | a folder with the app's source, the platform, and the app's framework (from the catalog) |
| **Gives back** | a source map: every screen, every path, the start screen, whether each is in scope, and for a screen the phone does not name, the words only it draws |
| **Uses a model** | no |
| **Depends on** | `catalog.py` (the app, its `Framework`, the `Platform`), `errors.py` |

## Use it alone

```bash
journey analyze wikipedia                       # clones the repository, then counts
journey analyze wikipedia --source ~/code/app   # or reads a folder where it is
journey analyze wikipedia --platform ios
```

```python
from pathlib import Path
from journey.catalog import Platform, find_app
from journey.source import analyze

source = analyze(find_app("wikipedia"), Platform.ANDROID, Path("~/code/app").expanduser())
print(source.summary())        # screens, paths, how many are in scope
```

## One reader a toolkit

Each UI toolkit has its own reader, in its own package, and every reader gives the same
four things (`reader.py`, `ToolkitReader`): screens, paths, the start screen, and the words
a screen alone draws. The app's `framework` in the catalog picks the readers
(`registry.py`); `analyzer.py` runs them in order and puts what they found together.

| Framework | Readers | Screens |
|---|---|---|
| `native` | views and Compose on Android, UIKit and SwiftUI on iOS | all of the below |
| `native-views` | `android/views.py` | manifest activities, fragments |
| `native-compose` | `android/compose.py` | Compose navigation destinations, and routes a `when` maps to what they draw |
| `uikit` | `ios/uikit.py` | view controllers |
| `swiftui` | `ios/swiftui.py` | SwiftUI views opened as a screen, the view each route case shows, the `@main` App's root view |
| `compose-multiplatform` | as `native` | |
| `flutter` | `flutter/` ([what it reads](flutter/README.md)) | widgets shown as routes: GoRouter, page routes, named routes |
| `react-native` | `react_native/` ([what it reads](react_native/README.md)) | routes tied to a component: React Navigation, react-native-navigation, an app's own route table |

## Scope

Not every screen can be reached by a signed-out walk that never pays. Each screen is
marked in scope or out, with a written reason: needs sign-in, internal (debug), unlinked
(nothing leads to it), behind a safety limit (paying, donating, publishing), or unseen (a
screen the phone does not name that draws no words of its own).

## Screens the phone does not name

Android says which activity is in front, not which Compose destination or Flutter route.
So such a screen gets the words only it draws: for Compose, the string resources and
on-screen literals its code uses, through every function it calls
(`android/compose_texts.py`); for Flutter, the literals and translated words (ARB) in all
the code it runs (`flutter/texts.py`); for SwiftUI, its literals and localized strings
(`ios/swiftui_texts.py`); for React Native, its text elements, titles and translated words
(`react_native/texts.py`). A word is kept only when no other screen and no code outside the
screens uses it (`words.py`). Coverage sees the screen when one of those words is on the
phone's screen.

Compose apps seldom call `navigate()` right inside a destination: they call a screen
function that navigates, an extension that always goes to one place, a wrapper handed the
route, or a launcher that puts the route in an Intent. Each function is read once for where
it navigates, and a call to it counts as a path from the destination the call is made in.

## An app's own route type

Many apps keep their screens in a type of their own, often in shared Kotlin Multiplatform
code: a sealed class or enum of routes mapped to what each draws (a typed destination, a
`when`, a `switch`) and opened by handing a route value on (`backStack.add(Route.Detail)`,
`path.append(.detail(id))`). A type counts only when the code navigates with it, never by
its name. How each toolkit reads it, and what it does not read, is in
[android/README.md](android/README.md) and [ios/README.md](ios/README.md); the source
map's notes count what was left out.

## Inside

`analyzer.py` runs the readers · `reader.py` what a reader gives · `registry.py` which
readers a framework needs · `android/` views, Compose, its route types, string resources ·
`ios/` UIKit, SwiftUI, its code and route types, its words ·
`flutter/` routes, a screen's code, its words · `react_native/` routes, a screen's code,
its words · `lang/` declarations a language (Kotlin, Java, Swift, Objective-C, Dart, JS/TS) · `code.py` reading one
file · `scan.py` reading a repository · `words.py` a screen's own words · `scope.py` the
scope rules · `checkout.py` getting the source · `model.py` the source map
