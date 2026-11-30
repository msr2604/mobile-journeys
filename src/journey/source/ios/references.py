"""What UIKit and SwiftUI screens share on iOS: a path is screen A's code referring to
screen B, whichever toolkit draws either, and the app opens on the screens its entry files
(app delegate, scene delegate, the `@main` App) refer to."""

import re
from pathlib import Path

from journey.source import scan
from journey.source.code import read_code
from journey.source.model import SourcePath, SourceScreen

EXTS = (".swift", ".m", ".h")           # where classes are declared
CODE_EXTS = (".swift", ".m")            # where code runs
_APP_ENTRY = re.compile(r"(AppDelegate|SceneDelegate|App)\.(swift|m)$")


def paths(root: Path, mine: list[SourceScreen], everyone: list[SourceScreen],
          ) -> list[SourcePath]:
    """The paths from one of `mine`: lines in a screen's code that use another of
    `everyone` as code. A line belongs to the nearest screen declared above it in its file,
    of any toolkit, so a file holding a view controller and a SwiftUI view is read the same
    whichever reader asks."""
    owners: dict[str, list[tuple[str, int]]] = {}
    for s in everyone:
        owners.setdefault(s.file, []).append((s.name, s.line))
        if s.file.endswith(".h"):                 # declared in X.h, written in X.m
            owners.setdefault(s.file[:-2] + ".m", []).append((s.name, s.line))
    refs = scan.find_references(root, owners, {s.name for s in everyone}, CODE_EXTS)
    own = {s.name for s in mine}
    return [SourcePath(src, dst, sites) for (src, dst), sites in sorted(refs.items())
            if src in own]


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
            entry |= {m.group(1) for m in ref.finditer(read_code(f))}
    return entry
