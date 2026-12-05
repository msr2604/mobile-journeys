# source/ios

The iOS readers: UIKit view controllers and SwiftUI views used as screens, the paths
between them, the screen the app opens on, and each SwiftUI screen's own words. Code
only, regex-level, nothing built or run.

| Item | What |
|---|---|
| **Takes in** | a folder with the app's Swift and Objective-C code, and its `Localizable.xcstrings` / `.strings` |
| **Gives back** | screens (`kind = "view_controller"` or `"swiftui"`), the paths between them, the start screen, the words only each SwiftUI screen draws, and notes on what it could not read |
| **Uses a model** | no |

## What it reads

- **UIKit** (`uikit.py`): concrete `UIViewController` subclasses; containers and base
  classes are not screens. A path is a line in screen A's code that uses screen B as code
  (`references.py`).
- **SwiftUI screens** (`swiftui.py`): the root of a hosting controller, what a
  `NavigationLink`, sheet, cover, popover or navigation destination shows (also inside an
  `if let`, an `else` or a `NavigationStack`), the view each case of the app's route enum
  shows, and the root view of the phone app's `@main` App.
- **Route enums** (`swiftui_code.py`): an enum is a route type when the code navigates
  with it: `.navigationDestination(for: Route.self)`, a stack of it (`var path:
  [Route]`), `.sheet(item:)` or `.fullScreenCover(item:)` on an optional of it, or
  `path.append(Route.x)`. Each `case` of a `switch` over it, and each `if case`, shows the
  view named for the case, else the first view it makes; a helper property it uses
  (`case .home: homeTab`) is followed three deep. A case that shows no view of the app's
  own but draws (a `List` written right there) is a screen named `Route.case`.
- **SwiftUI paths**: a screen's code is its type and extensions, the route blocks that
  show it, and the helper views and once-declared functions they use. A path is that code
  making another screen or handing a route value on (`path.append(.detail(id))`,
  `NavigationLink(value: Route.detail(id))`, `sheet = .detail(id)`, a callback given
  `.detail(id)`). `case .detail:`, `if case .detail = route` and `== .detail` read a
  route; they open nothing. A line inside a route `switch` is not a path from the view
  that holds the switch.
- **Start screen**: what the phone app's `@main` App shows in its `WindowGroup` (a view
  named for tests or previews is not it), unwrapped through views that only hold one
  other view. A watch app, widget, extension, App Clip or TV app has its own `@main` and
  is not it; when a UIKit app delegate starts the app, the screens the entry files refer
  to are the start.
- **Words** (`swiftui_texts.py`): the strings in `Text`, `Button`, `Label`,
  `navigationTitle`, `NSLocalizedString`, `String(localized:)` and similar, shown as the
  default-language `Localizable.xcstrings` or `en.lproj` / `Base.lproj` `.strings` says.
  iOS is not walked yet, so a SwiftUI screen without words of its own stays in scope.

## What it does not read

A `NavigationPath` of values that are not one enum, a route chosen at run time, a route
pushed only from code no screen uses, words written through a generated table
(`L10n.title`) or with an interpolation, and `#Preview` code. Route cases that show no
view found are listed in the source map's notes.
