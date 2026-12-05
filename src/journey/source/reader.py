"""What every toolkit reader gives: screens, the paths between them, the start screen, and
the words a screen alone draws.

A toolkit is one way of building screens (Android views, Jetpack Compose, UIKit, SwiftUI,
Flutter, React Native). Each has a reader in its own package; journey.source.registry says
which readers an app's framework needs, and journey.source.analyzer runs them in order and
puts what they found together.
"""

from pathlib import Path
from typing import Protocol

from journey.catalog import Platform
from journey.source.model import SourcePath, SourceScreen


class ToolkitReader(Protocol):
    """One toolkit's reader. The analyzer calls `screens` first, on every reader, then the
    rest with what all of them found (`everyone`), so a path may lead to a screen another
    toolkit draws. A reader is made fresh for each reading and may keep what `screens`
    read for the calls after it."""

    toolkit: str                       # "compose", "uikit", "flutter"...
    platform: Platform | None          # the platform its code is for; None for both
    code_exts: tuple[str, ...]         # the files its code is in (".kt", ".dart")
    unnamed_kinds: frozenset[str]      # kinds of screen the phone does not name: told apart
    #                                    by their own words only (docs/COVERAGE.md)

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        """The screens in the code under `root`. `notes` collects what a person should know
        about the count (what could not be read)."""
        ...

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        """The paths that start on one of this reader's screens (`mine`)."""
        ...

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        """The screen the app opens on, as far as this toolkit says ("" if not known;
        several are written "A,B")."""
        ...

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        """For a screen the phone does not name: the words only it draws, by screen name.
        Empty for a toolkit whose screens the phone names."""
        ...

    def same_screens(self, root: Path, everyone: list[SourceScreen]) -> dict[str, str]:
        """Screens that are one page under two names (a SwiftUI view and the controller
        that hosts it): the name to drop -> the name to keep. Empty for most toolkits."""
        ...
