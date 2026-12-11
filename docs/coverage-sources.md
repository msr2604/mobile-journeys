# What is counted as a screen

The [mobile-screen-graph](https://github.com/msr2604/mobile-screen-graph) package reads the
app's code without building it. It has one reader per UI toolkit.

## 🗺️ Screens and paths

| Toolkit | A screen is | A path A → B is |
|---|---|---|
| Android views | an activity in a manifest; a `Fragment` subclass | code in A that uses B |
| Jetpack Compose | a navigation destination (`composable("route")`) | `navigate(...)` in A's code |
| UIKit | a `UIViewController` subclass | code in A that uses B |
| SwiftUI | a view used as a screen: `NavigationLink`, a sheet, a route case | A's code making B |
| Flutter | a widget shown as a route: `GoRoute`, `MaterialPageRoute` | `Navigator.push`, `go`, `pushNamed` in A's code |
| React Native | a route tied to a component: `<Stack.Screen>` | `navigate('B')` in A's code |

Every path keeps the `file:line` where it was seen. Tests, build output and third-party
folders are skipped.

## 📱 Only the phone app

Watch, TV, car, widget and extension targets are left out, by the name of their top
folder. The source map's notes name each folder left out. If the phone app lives in such
a folder, point the app's `source_subdir` at it.

## 🔤 Words of its own

The phone does not name Compose, Flutter or React Native screens. So the reader keeps, for
each, the words only that screen draws. One of them on screen means that screen is showing.

Server text can repeat an app's words, so the match is strict:

| Rule | Why |
|---|---|
| Case must match | "Nutrient levels" from a product is not the heading "Nutrient Levels" |
| One word gives way to a screen seen by more words | one word is likely data that matches by chance |

## 🔍 Which journeys a change can touch

`journey affected APP --diff A..B` maps each changed file to its screens. Then it maps
each screen to the journeys whose walks showed it. A file that defines no known screen
(shared code, a layout, a string) is listed apart: it can touch any journey.
