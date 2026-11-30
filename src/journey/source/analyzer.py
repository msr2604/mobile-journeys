"""Stage 2: count the app's screens and paths from its source code.

This is a measuring stick, nothing more: the explorer never reads it. At the end of a run,
coverage compares what the explorer reached with what the code says exists and is in scope
(docs/COVERAGE.md).

The work is done by toolkit readers (journey.source.reader), picked by the app's framework
(journey.source.registry). This module runs them and puts what they found together.
"""

from pathlib import Path

from journey.catalog import App, Platform
from journey.source import registry, scan, scope
from journey.source.model import SourceMap, SourcePath, SourceScreen
from journey.source.reader import ToolkitReader

START_PATH = "(navigation start destination)"     # the site of a path into a later reader's
#                                                   start screen: the host opens it


def analyze(app: App, platform: Platform, root: Path, commit: str = "") -> SourceMap:
    """Read `root` (the app's source for `platform`) into a classified source map.
    `commit` names the version that was read; getting the source, and asking git which
    version it is, is the caller's job, so this reader only ever reads files."""
    notes: list[str] = []
    code_root = root / app.source_subdir if app.source_subdir else root
    readers = registry.readers_for(app.framework, platform)
    if not readers:
        notes.append(f"no reader counts {app.framework} screens on {platform.label}")
    screens, paths, start = _read(readers, code_root, notes)
    source = SourceMap(app=app.id, platform=platform.value, root=str(code_root),
                       commit=commit, start=start, screens=screens, paths=paths,
                       notes=notes)
    exts = tuple(dict.fromkeys(e for r in readers for e in r.code_exts))
    links = scan.helper_links(code_root, exts, {s.name: s.file for s in screens})
    rules = [(r.pattern, r.scope, r.why) for r in app.scope_rule]
    unnamed = frozenset().union(*(r.unnamed_kinds for r in readers))
    return scope.classify(source, code_root, frozenset(links), rules, unnamed)


def _read(readers: list[ToolkitReader], root: Path, notes: list[str],
          ) -> tuple[list[SourceScreen], list[SourcePath], str]:
    """Every reader's screens (the first reader to name a screen keeps it), paths and the
    app's start screen."""
    found = [(r, r.screens(root, notes)) for r in readers]
    screens: list[SourceScreen] = []
    for _, mine in found:
        known = {s.name for s in screens}
        screens += [s for s in mine if s.name not in known]
    paths: list[SourcePath] = []
    start = ""
    for position, (reader, mine) in enumerate(found):
        words = reader.texts(root, mine)
        for s in mine:
            if words.get(s.name):
                s.texts = words[s.name]
        paths += reader.paths(root, mine, screens)
        own_start = reader.start(root, screens)
        if position == 0:
            start = own_start
        elif own_start and start and own_start != start:
            paths.append(SourcePath(start, own_start, [START_PATH]))   # the host opens it
    return screens, paths, start
