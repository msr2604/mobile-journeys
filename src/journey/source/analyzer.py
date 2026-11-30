"""Stage 2: count the app's screens and paths from its source code.

This is a measuring stick, nothing more: the explorer never reads it. At the end of a run,
coverage compares what the explorer reached with what the code says exists and is in scope
(docs/COVERAGE.md).
"""

from pathlib import Path

from journey.catalog import App, Platform
from journey.source import android, compose, ios, scan, scope, texts
from journey.source.model import SourceMap, SourcePath, SourceScreen

# Frameworks whose screens this reader understands. Others (Flutter, React Native) keep
# their screens in one host activity; reading their route tables is future work.
SUPPORTED = ("native", "compose-multiplatform")


def analyze(app: App, platform: Platform, root: Path, commit: str = "") -> SourceMap:
    """Read `root` (the app's source for `platform`) into a classified source map.
    `commit` names the version that was read; getting the source, and asking git which
    version it is, is the caller's job, so this reader only ever reads files."""
    notes: list[str] = []
    if app.framework not in SUPPORTED:
        notes.append(f"{app.framework} apps keep their screens in one host screen; this "
                     "reader counts native and Compose screens only, so the numbers here "
                     "are a floor, not the app's whole map")
    code_root = root / app.source_subdir if app.source_subdir else root
    screens: list[SourceScreen]
    paths: list[SourcePath]
    if platform is Platform.ANDROID:
        screens = android.screens(code_root, notes)
        paths = android.paths(code_root, screens)
        start = android.launcher(code_root)
        dests, nav, nav_start = compose.compose(code_root)
        if dests:
            words = texts.destination_texts(code_root)
            for d in dests:
                d.texts = words.get(d.name, [])
        known = {s.name for s in screens}
        screens += [d for d in dests if d.name not in known]
        paths += nav
        if nav_start and start:          # the launcher activity hosts the navigation graph
            paths.append(SourcePath(start, nav_start, ["(navigation start destination)"]))
    else:
        screens = ios.screens(code_root)
        paths = ios.paths(code_root, screens)
        start = ",".join(sorted(ios.entry_screens(code_root, screens)))
    source = SourceMap(app=app.id, platform=platform.value, root=str(code_root),
                       commit=commit, start=start, screens=screens, paths=paths,
                       notes=notes)
    exts = android.EXTS if platform is Platform.ANDROID else ios.CODE_EXTS
    links = scan.helper_links(code_root, exts, {s.name: s.file for s in screens})
    rules = [(r.pattern, r.scope, r.why) for r in app.scope_rule]
    return scope.classify(source, code_root, frozenset(links), rules)
