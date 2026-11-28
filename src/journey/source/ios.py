"""iOS screens and paths from Swift / Objective-C source.

Screens: concrete UIViewController subclasses (containers such as navigation and tab bar
controllers are not screens of their own), plus SwiftUI views used as a screen: the root of
a hosting controller or the target of a NavigationLink, sheet, cover or destination.
Paths: screen A's code refers to screen B.
"""

import re
from pathlib import Path

from journey.source import scan
from journey.source.model import SourcePath, SourceScreen

EXTS = (".swift", ".m", ".h")
CODE_EXTS = (".swift", ".m")
ROOTS = {"UIViewController", "UITableViewController", "UICollectionViewController",
         "UIPageViewController", "UIHostingController", "UISplitViewController"}
CONTAINERS = {"UINavigationController", "UITabBarController"}
_SWIFTUI_SCREEN = re.compile(
    r"(?:rootView:\s*|destination:\s*|(?:\.sheet|\.fullScreenCover|\.navigationDestination|"
    r"\.popover)\b[^\n{]*\{\s*(?:\w+\s+in\s+)?)(\w+)\s*\(")
_APP_ENTRY = re.compile(r"(AppDelegate|SceneDelegate|App)\.(swift|m)$")


def screens(root: Path) -> list[SourceScreen]:
    classes = scan.index_classes(root, EXTS)
    subs = scan.subclasses(classes)
    candidates = scan.descendants(classes, ROOTS)
    containers = scan.descendants(classes, CONTAINERS)
    used = scan.used_directly(root, EXTS, {n for n in candidates if subs.get(n)})
    found: dict[str, SourceScreen] = {}
    for name in candidates - containers:
        c = classes[name]
        if not scan.is_base_class(c, subs, candidates, used):
            found[name] = SourceScreen(name, "view_controller", c.file, c.line)
    views = {n for n, c in classes.items() if "View" in c.supers}
    for f in scan.source_files(root, (".swift",)):
        for m in _SWIFTUI_SCREEN.finditer(scan.read_code(f)):
            name = m.group(1)
            if name in views and name not in found:
                c = classes[name]
                found[name] = SourceScreen(name, "swiftui", c.file, c.line)
    return sorted(found.values(), key=lambda s: s.name)


def paths(root: Path, found: list[SourceScreen]) -> list[SourcePath]:
    owners: dict[str, list[tuple[str, int]]] = {}
    for s in found:
        owners.setdefault(s.file, []).append((s.name, s.line))
        if s.file.endswith(".h"):                 # declared in X.h, written in X.m
            owners.setdefault(s.file[:-2] + ".m", []).append((s.name, s.line))
    refs = scan.find_references(root, owners, {s.name for s in found}, CODE_EXTS)
    return [SourcePath(src, dst, sites) for (src, dst), sites in sorted(refs.items())]


def entry_screens(root: Path, found: list[SourceScreen]) -> set[str]:
    """Screens the app's entry files (app / scene delegate, @main App) refer to."""
    names = {s.name for s in found}
    if not names:
        return set()
    ref = re.compile(r"\b(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True))
                     + r")\b")
    entry: set[str] = set()
    for f in scan.source_files(root, CODE_EXTS):
        if _APP_ENTRY.search(f.name):
            entry |= {m.group(1) for m in ref.finditer(scan.read_code(f))}
    return entry
