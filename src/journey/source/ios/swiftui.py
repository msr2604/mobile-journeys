"""SwiftUI screens: views used as a screen, not every view. A view is a screen when it is
the root of a hosting controller or what a NavigationLink, sheet, cover, popover or
navigation destination opens."""

import re
from pathlib import Path

from journey.source import scan
from journey.source.code import read_code
from journey.source.ios.references import EXTS
from journey.source.model import SourceScreen

_SCREEN = re.compile(
    r"(?:rootView:\s*|destination:\s*|(?:\.sheet|\.fullScreenCover|\.navigationDestination|"
    r"\.popover)\b[^\n{]*\{\s*(?:\w+\s+in\s+)?)(\w+)\s*\(")


def screens(root: Path) -> list[SourceScreen]:
    """The SwiftUI views opened as a screen somewhere in the app's Swift code, by name."""
    classes = scan.index_classes(root, EXTS)
    views = {n for n, c in classes.items() if "View" in c.supers}
    found: dict[str, SourceScreen] = {}
    for f in scan.source_files(root, (".swift",)):
        for m in _SCREEN.finditer(read_code(f)):
            name = m.group(1)
            if name in views and name not in found:
                c = classes[name]
                found[name] = SourceScreen(name, "swiftui", c.file, c.line)
    return sorted(found.values(), key=lambda s: s.name)
