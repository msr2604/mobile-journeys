"""Class declarations read from each language a toolkit is written in: one module a
language, all giving back the same `ClassDef`s. Nothing here knows a UI toolkit.
JavaScript and TypeScript (`js.py`) have no classes worth counting as screens: that module
gives a file's top-level declarations, imports and exports instead."""

from collections.abc import Callable
from pathlib import Path

from journey.source.code import ClassDef, read_code
from journey.source.lang import dart, java, kotlin, objc, swift

PARSERS: dict[str, Callable[[str, str], list[ClassDef]]] = {
    ".kt": kotlin.classes, ".java": java.classes, ".swift": swift.classes,
    ".h": objc.classes, ".m": objc.classes, ".dart": dart.classes}


def parse_classes(path: Path, root: Path) -> list[ClassDef]:
    """The classes declared in the file at `path` (named from `root`); none for a language
    without a parser."""
    parse = PARSERS.get(path.suffix)
    return parse(read_code(path), path.relative_to(root).as_posix()) if parse else []
