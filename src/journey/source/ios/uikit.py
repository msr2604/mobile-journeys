"""UIKit screens: concrete UIViewController subclasses, from Swift and Objective-C.

Containers such as navigation and tab bar controllers are not screens of their own, and
neither is a base class that other screens only extend.
"""

from pathlib import Path

from journey.source import scan
from journey.source.ios.references import EXTS
from journey.source.model import SourceScreen

ROOTS = {"UIViewController", "UITableViewController", "UICollectionViewController",
         "UIPageViewController", "UIHostingController", "UISplitViewController"}
CONTAINERS = {"UINavigationController", "UITabBarController"}


def screens(root: Path) -> list[SourceScreen]:
    """The view controllers that are screens, by name."""
    classes = scan.index_classes(root, EXTS)
    subs = scan.subclasses(classes)
    candidates = scan.descendants(classes, ROOTS)
    containers = scan.descendants(classes, CONTAINERS)
    used = scan.used_directly(root, EXTS, {n for n in candidates if subs.get(n)})
    found: list[SourceScreen] = []
    for name in sorted(candidates - containers):
        c = classes[name]
        if not scan.is_base_class(c, subs, candidates, used):
            found.append(SourceScreen(name, "view_controller", c.file, c.line))
    return found
