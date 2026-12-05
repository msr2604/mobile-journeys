"""Which walked journeys a change to the app's code can touch.

- Files to screens: the source map says which file each screen is defined in
  (`SourceScreen.file`, relative to the code the reader read). A changed file that defines
  no known screen is listed apart, never dropped.
- Screens to journeys: what the referee saw at each step of a walk (the screens the phone
  named, and the screens seen by their own words), and the journey the step was part of.

Only screens are followed. A change outside them (shared code, networking, a layout or a
string file, a view model) can change any journey; this cannot see that, and says so by
listing the file as one that matched no screen.
"""

import posixpath
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

from journey.coverage.measure import Seen
from journey.source.model import SourceMap


@dataclass(slots=True)
class Affected:
    journeys: dict[str, list[str]] = field(default_factory=dict)  # journey id -> the changed
    #                                                               screens its walks showed
    files: dict[str, list[str]] = field(default_factory=dict)     # changed file -> its screens
    unmatched: list[str] = field(default_factory=list)            # files that define no screen
    not_walked: list[str] = field(default_factory=list)           # changed screens no walk showed

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def screens_by_journey(steps: Iterable[Mapping[str, Any]],
                       seen: Iterable[Seen]) -> dict[str, set[str]]:
    """For one walk: the screens showing at the steps of each journey. `seen` is what the
    referee saw at each of `steps`, in the same order (`seen_from_steps`). A step that
    belongs to no journey (getting the app ready, looking around) is left out."""
    shown: dict[str, set[str]] = {}
    for step, what in zip(steps, seen, strict=False):
        journey_id = str(step.get("journey_id") or "")
        if journey_id:
            shown.setdefault(journey_id, set()).update(what.showing, what.by_text)
    return shown


def affected(source: SourceMap, files: Iterable[str],
             walked: Mapping[str, Iterable[str]], prefix: str = "") -> Affected:
    """The journeys whose walks showed a screen defined in one of `files`.

    `files`: changed files, relative to the top of the app's repository (or to the code
    the source map was read from). `prefix`: where that code sits in the repository
    ("" at its top), taken off a file's path before it is compared. `walked`: journey id
    -> the screens its walks showed (`screens_by_journey`)."""
    defined: dict[str, list[str]] = {}
    for screen in source.screens:
        defined.setdefault(_plain(screen.file), []).append(screen.name)
    top = _plain(prefix)
    result = Affected()
    changed: set[str] = set()
    for given in dict.fromkeys(f.strip() for f in files if f.strip()):
        path = _plain(given)
        inside = path[len(top) + 1:] if top and path.startswith(top + "/") else path
        screens = defined.get(inside) or defined.get(path) or []
        if screens:
            result.files[given] = sorted(screens)
            changed.update(screens)
        else:
            result.unmatched.append(given)
    shown: set[str] = set()
    for journey_id, showed in walked.items():
        hit = sorted(changed & set(showed))
        if hit:
            result.journeys[journey_id] = hit
            shown.update(hit)
    result.not_walked = sorted(changed - shown)
    return result


def _plain(path: str) -> str:
    """A path written one way: forward slashes, no "." or "a/.." in it, no leading "/"."""
    path = path.replace("\\", "/").strip()
    plain = posixpath.normpath(path).lstrip("/") if path else ""
    return "" if plain == "." else plain
