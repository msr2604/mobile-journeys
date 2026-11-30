"""The React Native reader, not written yet: it counts nothing and says so.

What it would read is in this package's README.
"""

from pathlib import Path

from journey.catalog import Platform
from journey.source.model import SourcePath, SourceScreen


class ReactNativeReader:
    """A ToolkitReader that finds no screens, with a note saying why."""

    toolkit = "react-native"
    platform: Platform | None = None          # one JavaScript code base for both platforms
    code_exts: tuple[str, ...] = (".js", ".jsx", ".ts", ".tsx")
    unnamed_kinds = frozenset({"react_native"})

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        notes.append("react-native apps are not read yet: their screens are routes in "
                     "JavaScript or TypeScript (React Navigation), which this reader does "
                     "not read, so no screen or path is counted")
        return []

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        return []

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        return ""

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        return {}
