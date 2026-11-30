# source/flutter

The Flutter reader: screens, paths, the start screen and each screen's own words, read
from the app's Dart code. Code only, regex-level, nothing built or run.

| | |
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
AutoRoute and Beamer route tables. Two widget classes of one name in two files are read as
one screen.
