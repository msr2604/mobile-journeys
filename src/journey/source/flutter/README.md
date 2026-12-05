# source/flutter

The Flutter reader: screens, paths, the start screen and each screen's own words, read
from the app's Dart code. Code only, regex-level, nothing built or run.

| Item | What |
|---|---|
| **Takes in** | a folder with the app's Dart code (`lib/`) and its `l10n.yaml` / ARB files |
| **Gives back** | Flutter screens (`kind = "flutter"`), the paths between them, the start screen, the words only each screen draws, and notes on what it could not read |
| **Uses a model** | no |
| **Depends on** | `catalog.py`, `source/model.py`, `source/scan.py`, `source/code.py`, `source/lang/dart.py`, `source/words.py` |

## What it reads

- **Screens** (`routes.py`): widgets shown as routes. A `GoRoute(path:, builder:)` or
  `pageBuilder:` (nested `routes:` too), a GetX `GetPage`, what a page route builds
  (`MaterialPageRoute`, `CupertinoPageRoute`, `PageRouteBuilder`, an app's own route
  class), a named-route table entry and `home:`. The screen is the first widget of the
  app's own a builder builds that is not a frame around another (handed a `child:`,
  `body:` or `builder:`); a builder that calls a function is followed two calls deep.
- **Pages handed to a navigation wrapper** (`routes.py`): a widget whose own page route
  shows one of its parameters (`NavTile({this.target})` pushing
  `MaterialPageRoute(builder: (_) => target!)`) is a wrapper. Each widget written out as
  that parameter (`NavTile(target: AboutPage())`) is a screen of its own, with its own
  words, and the screen whose code builds the tile can open it.
- **Which class a name means** (`widgets.py`): a class is known by its file and its name.
  Two classes of one name in two files are two screens, named after the folder that tells
  them apart (`onboarding/PreferencesPage`, `preferences_v2/PreferencesPage`). A use of
  the name means the class in the same file, else the one the file imports (directly, or
  through a file that `export`s it; `part` files share their library's imports).
- **Paths**: a navigation call in the code a screen runs (`widgets.py`: its class, its
  State class, every widget it builds that is not a screen, every function it calls),
  to another screen. Calls are `Navigator.push(context, MaterialPageRoute(...))`, and
  `push`, `go`, `pushNamed`, `goNamed`... handed a path (matched against the route table,
  `:id` matching anything), a route name, or a constant or function that names a route's
  path constant.
- **Start screen**: GoRouter's `initialLocation`, else its `/` route, and `home:`.
- **Own words** (`texts.py`): `Text('...')`, `tooltip: '...'` and the like, and
  `AppLocalizations.of(context).key` / `appLocalizations.key` looked up in the template
  ARB file; kept only when one screen alone draws them.

## What it cannot read

Said in the source map's notes, never guessed: a route built at run time or handed in,
dialogs and bottom sheets (shown over a screen, not counted as one), `onGenerateRoute`,
AutoRoute and Beamer route tables, a page handed to a wrapper in a variable or built at
run time (counted), and a use of a class name declared in several files where the file's
imports do not settle which one is meant (named in the notes, not followed). A page a tab
shows inside a screen without pushing a route is part of that screen.
