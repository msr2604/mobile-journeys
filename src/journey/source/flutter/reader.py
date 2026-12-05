"""The Flutter reader, as journey.source.reader.ToolkitReader.

Screens are the widgets shown as routes (`routes.py`); a path is a navigation call in the
code a screen runs (`widgets.py`: its class, its State, what it builds and calls) to another
screen; the start screen is the router's first location or the app's `home:`. Android and
iOS name no Flutter screen, so each is told apart by its own words (`texts.py`).
"""

from pathlib import Path

from journey.catalog import Platform
from journey.source.flutter import routes, texts, widgets
from journey.source.model import SourcePath, SourceScreen


class FlutterReader:
    """Flutter screens and paths, read from the app's Dart code."""

    toolkit = "flutter"
    platform: Platform | None = None          # one Dart code base for both platforms
    code_exts: tuple[str, ...] = widgets.EXTS
    unnamed_kinds = frozenset({"flutter"})

    def __init__(self) -> None:
        self._code: widgets.Code | None = None
        self._routes: routes.Reader | None = None
        self._runs: dict[str, list[widgets.Piece]] = {}

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        code = self._code = widgets.read(root)
        if not code.files:
            notes.append("no Dart code found for this flutter app")
            return []
        found = self._routes = routes.Reader(code)
        found.read_table()
        found.read_page_routes()
        found.read_start()
        names = {n for n in found.found.screens if n in code.classes}
        screens = [SourceScreen(n, "flutter", code.classes[n].file, code.classes[n].line)
                   for n in sorted(names)]
        self._runs = {n: code.runs(n, names) for n in sorted(names)}
        for pieces in self._runs.values():           # read every navigation call now, so
            for piece in pieces:                     # the notes can say what was not read
                found.targets(piece)
        notes += found.notes()
        return screens

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        if self._code is None or self._routes is None:
            return []
        known = {s.name for s in mine}
        edges: dict[tuple[str, str], list[str]] = {}
        for screen, pieces in self._runs.items():
            for rel, start, end in pieces:
                for at, opened in self._routes.targets((rel, start, end)):
                    site = f"{rel}:{self._code.files[rel].line(at)}"
                    for target in opened:
                        if target != screen and target in known:
                            edges.setdefault((screen, target), []).append(site)
        return [SourcePath(src, dst, sorted(set(sites), key=_site_order))
                for (src, dst), sites in sorted(edges.items())]

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        if self._routes is None:
            return ""
        known = {s.name for s in everyone}
        return ",".join(sorted({s for s in self._routes.found.start if s in known}))

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        if self._code is None or not mine:
            return {}
        return texts.screen_texts(root, self._code, self._runs)

    def same_screens(self, root: Path, everyone: list[SourceScreen]) -> dict[str, str]:
        return {}


def _site_order(site: str) -> tuple[str, int]:
    rel, _, line = site.rpartition(":")
    return rel, int(line)
