"""The two iOS toolkit readers, as journey.source.reader.ToolkitReader: UIKit and
SwiftUI. Both read paths and the start screen against every iOS screen, so a view
controller that opens a SwiftUI view (and back) is a path either way."""

from pathlib import Path

from journey.catalog import Platform
from journey.source.ios import references, swiftui, uikit
from journey.source.model import SourcePath, SourceScreen

IOS_KINDS = ("view_controller", "swiftui")


class _IOSReader:
    """What the two share: paths, the start screen, and no words (iOS names neither)."""

    platform: Platform | None = Platform.IOS
    unnamed_kinds: frozenset[str] = frozenset()

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        return references.paths(root, mine, _ios(everyone))

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        return ",".join(sorted(references.entry_screens(root, _ios(everyone))))

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        return {}


def _ios(screens: list[SourceScreen]) -> list[SourceScreen]:
    return [s for s in screens if s.kind in IOS_KINDS]


class UIKitReader(_IOSReader):
    """Concrete view controllers."""

    toolkit = "uikit"
    code_exts: tuple[str, ...] = references.CODE_EXTS

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        return uikit.screens(root)


class SwiftUIReader(_IOSReader):
    """SwiftUI views opened as a screen."""

    toolkit = "swiftui"
    code_exts: tuple[str, ...] = (".swift",)

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        return swiftui.screens(root)
