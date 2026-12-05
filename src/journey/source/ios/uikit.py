"""UIKit screens: concrete UIViewController subclasses, from Swift and Objective-C.

Containers such as navigation and tab bar controllers are not screens of their own, and
neither is a base class that other screens only extend, nor a hosting controller that
shows whatever SwiftUI view it is handed (`class Sheet<Content: View>:
UIHostingController<Content>`): the view is the screen.

A controller that hosts one SwiftUI view (`class SettingsViewController:
UIHostingController<SettingsView>`) is one page with two names. `hosted` says which view
each such controller shows, so the two are counted as one screen.
"""

import re
from pathlib import Path

from journey.source import scan
from journey.source.code import ClassDef, read_code
from journey.source.ios.references import EXTS
from journey.source.model import SourceScreen

ROOTS = {"UIViewController", "UITableViewController", "UICollectionViewController",
         "UIPageViewController", "UIHostingController", "UISplitViewController"}
CONTAINERS = {"UINavigationController", "UITabBarController"}
HOSTS = {"UIHostingController"}
# `class Name<Params>: Base<View>`: the class, its own type parameters, the view it hosts
_HOST = re.compile(r"\bclass[ \t]+(\w+)[ \t]*(<[^>{\n]*>)?[ \t]*:[ \t]*[\w.]+[ \t]*"
                   r"<[ \t]*([\w.]+)[ \t]*>")


def screens(root: Path, notes: list[str] | None = None) -> list[SourceScreen]:
    """The view controllers that are screens, by name. `notes` collects what a person
    should know about the count."""
    twice: set[str] = set()
    classes = scan.index_classes(root, EXTS, twice)
    subs = scan.subclasses(classes)
    candidates = scan.descendants(classes, ROOTS)
    containers = scan.descendants(classes, CONTAINERS)
    handed = {name for name, view in _hosting(root, classes).items() if not view}
    used = scan.used_directly(root, EXTS, {n for n in candidates if subs.get(n)})
    found: list[SourceScreen] = []
    for name in sorted(candidates - containers - handed):
        c = classes[name]
        if not scan.is_base_class(c, subs, candidates, used):
            found.append(SourceScreen(name, "view_controller", c.file, c.line))
    shared = scan.twice_note(twice, (s.name for s in found))
    if shared and notes is not None:
        notes.append(shared)
    return found


def hosted(root: Path) -> dict[str, str]:
    """Hosting controller -> the one SwiftUI view it is declared to show."""
    return {name: view
            for name, view in _hosting(root, scan.index_classes(root, EXTS)).items() if view}


def _hosting(root: Path, classes: dict[str, ClassDef]) -> dict[str, str]:
    """Each hosting controller declared with the view it shows: `class A:
    UIHostingController<V>` -> V. "" when the view is the class's own type parameter (it
    shows what it is handed)."""
    found: dict[str, str] = {}
    texts: dict[str, str] = {}
    for name in scan.descendants(classes, HOSTS):
        c = classes[name]
        if not c.file.endswith(".swift"):
            continue
        if c.file not in texts:
            texts[c.file] = read_code(root / c.file)
        for m in _HOST.finditer(texts[c.file]):
            if m.group(1) == name:
                view = m.group(3)           # a nested type (`A.Content`) names no screen
                params = re.findall(r"\w+", re.sub(r":[^,>]*", "", m.group(2) or ""))
                found[name] = "" if view in params else view
    return found
