"""Which Compose destination is showing, told by its own words on the phone's screen.

Android names the activity in front, not the Compose destination inside it. The source map
lists, for each destination, the words only it draws (journey.source.texts). When one of
them is on screen, in the app's own window, that destination is showing; when none is, it is
not known, and nothing is guessed. Code compares the words; no model is asked.
"""

import json
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from journey.source.model import SourceMap
from journey.source.texts import normal


def screen_words(tree: Mapping[str, Any]) -> set[str]:
    """The texts and descriptions the app in front draws (a saved element tree), as compared."""
    app = tree.get("foreground", "")
    return {normal(value) for e in tree.get("elements", ())
            if e.get("package") == app
            for value in (e.get("text", ""), e.get("desc", "")) if value}


def saved_words(path: Path) -> frozenset[str]:
    """`screen_words` of a saved element tree (none if it cannot be read)."""
    try:
        return _saved_words(str(path), path.stat().st_mtime_ns)
    except OSError:
        return frozenset()


@lru_cache(maxsize=4096)
def _saved_words(path: str, _mtime: int) -> frozenset[str]:
    try:
        tree = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    return frozenset(screen_words(tree)) if isinstance(tree, dict) else frozenset()


def seen_by_text(source: SourceMap, on_screen: set[str] | frozenset[str]) -> tuple[str, ...]:
    """The screens whose own words are among `on_screen` (from `screen_words`), sorted."""
    return tuple(sorted(s.name for s in source.screens
                        if any(normal(t) in on_screen for t in s.texts)))
