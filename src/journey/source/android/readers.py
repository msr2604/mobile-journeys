"""The two Android toolkit readers, as journey.source.reader.ToolkitReader: views (the
manifest, activities, fragments) and Jetpack Compose (navigation destinations)."""

from pathlib import Path

from journey.catalog import Platform
from journey.source.android import compose, compose_texts, views
from journey.source.model import SourcePath, SourceScreen


class ViewsReader:
    """Activities and fragments; the start screen is the launcher activity."""

    toolkit = "views"
    platform: Platform | None = Platform.ANDROID
    code_exts: tuple[str, ...] = views.EXTS
    unnamed_kinds: frozenset[str] = frozenset()     # Android names activities and fragments

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        return views.screens(root, notes)

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        return views.paths(root, mine)

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        return views.launcher(root)

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        return {}

    def same_screens(self, root: Path, everyone: list[SourceScreen]) -> dict[str, str]:
        return {}


class ComposeReader:
    """Navigation destinations, the navigate() calls between them, and each one's own
    words; the start screen is the graph's start destination."""

    toolkit = "compose"
    platform: Platform | None = Platform.ANDROID
    code_exts: tuple[str, ...] = (".kt",)
    unnamed_kinds = frozenset({"compose"})

    def __init__(self) -> None:
        self._paths: list[SourcePath] = []
        self._start = ""

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        dests, self._paths, self._start = compose.compose(root, notes)
        return dests

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        return self._paths

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        return self._start

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        return compose_texts.destination_texts(root) if mine else {}

    def same_screens(self, root: Path, everyone: list[SourceScreen]) -> dict[str, str]:
        return {}
