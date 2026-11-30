"""The Flutter reader, not written yet: it counts nothing and says so."""

from pathlib import Path

from journey.catalog import Platform
from journey.source.model import SourcePath, SourceScreen


class FlutterReader:
    """A ToolkitReader that finds no screens, with a note saying why."""

    toolkit = "flutter"
    platform: Platform | None = None          # one Dart code base for both platforms
    code_exts: tuple[str, ...] = (".dart",)
    unnamed_kinds = frozenset({"flutter"})

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        notes.append("flutter apps are not read yet, so no screen or path is counted")
        return []

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        return []

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        return ""

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        return {}
