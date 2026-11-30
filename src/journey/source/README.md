# source

Stage 2: count the app's screens and the paths between them from its source code. A
measuring stick only: the agent that walks the app never sees it.

| | |
|---|---|
| **Takes in** | a folder with the app's source (Android or iOS) |
| **Gives back** | a source map: every screen, every path, and whether each is in scope |
| **Uses a model** | no |
| **Depends on** | `catalog.py`, `errors.py` |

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

## Scope

Not every screen can be reached by a signed-out walk that never pays. Each screen is
marked in scope or out, with a written reason: needs sign-in, internal (debug), unlinked
(nothing leads to it), or behind a safety limit (paying, donating, publishing).

It reads native Android (activities, fragments, Compose navigation) and native iOS
(UIKit, SwiftUI). Flutter and React Native keep their screens inside one host screen and
are not counted yet.

Compose apps seldom call `navigate()` right inside a destination. They call a screen
function that navigates, an extension that always goes to one place
(`nav.showDetail(id)`), a wrapper handed the route (`nav.goFromHome(Routes.SETTINGS)`), or
a launcher that puts the route in an Intent to the host activity. Each function is read
once for where it navigates, and a call to it counts as a path from the destination the
call is made in. Calls are matched by name, as no types are read: the same file first,
then the class it is called on (`ReportLauncher.open()`), then the one file that declares
that name. A name declared in several files is not followed. Code outside every
destination (the host activity, a service) is credited to the start destination.

Android says which activity is in front, not which Compose destination. So each
destination also gets the words only it draws (`texts.py`): the string resources and
on-screen literals its code uses, through every function it calls, kept only when no other
destination and no code outside the destinations uses them. Coverage sees a destination
when one of those words is on the phone's screen. A destination that draws no words of its
own cannot be told apart and is left out of coverage ("unseen").

## Inside

`android.py` · `ios.py` · `compose.py` the readers · `texts.py` each Compose destination's own words · `scan.py` reading code without building it ·
`scope.py` the scope rules · `checkout.py` getting the source · `model.py` the source map
