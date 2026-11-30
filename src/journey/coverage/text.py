"""Which screen is showing, told by its own words on the phone's screen.

The phone names some screens itself (Android: the activity and fragments in front) and not
others: a Compose destination, a Flutter route, anything a toolkit draws inside one host
screen. For those, the source map lists the words only that screen draws (the toolkit
readers in journey.source). When one of them is on the phone's screen, in the app's own
window, that screen is showing; when none is, it is not known, and nothing is guessed. Code
compares the words; no model is asked.

A saved screen is read with the screen types (journey.screen), so this module never
depends on how a look at the phone is written to a file.
"""

import json
from functools import lru_cache
from pathlib import Path

from journey.screen import Observation, screen_from_dict
from journey.source.model import SourceMap
from journey.source.words import normal


def screen_words(obs: Observation) -> set[str]:
    """The texts and descriptions the app in front draws, as compared."""
    return {normal(value) for e in obs.elements if e.package == obs.foreground
            for value in (e.text, e.desc) if value}


def saved_words(path: Path) -> frozenset[str]:
    """`screen_words` of a saved look at the phone (none if it cannot be read)."""
    try:
        return _saved_words(str(path), path.stat().st_mtime_ns)
    except OSError:
        return frozenset()


@lru_cache(maxsize=4096)
def _saved_words(path: str, _mtime: int) -> frozenset[str]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        obs = screen_from_dict(raw) if isinstance(raw, dict) else None
    except (OSError, ValueError, TypeError):
        return frozenset()
    return frozenset(screen_words(obs)) if obs is not None else frozenset()


def seen_by_text(source: SourceMap, on_screen: set[str] | frozenset[str]) -> tuple[str, ...]:
    """The screens whose own words are among `on_screen` (from `screen_words`), sorted."""
    return tuple(sorted(s.name for s in source.screens
                        if any(normal(t) in on_screen for t in s.texts)))
