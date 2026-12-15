"""Which screen is showing, told by its own words on the phone's screen.

The phone names some screens itself (Android: the activity and fragments in front) and not
others: a Compose destination, a Flutter route, anything a toolkit draws inside one host
screen. For those, the source map lists the words only that screen draws (the toolkit
readers in mobile-screen-graph). When one of them is on the phone's screen, in the app's own
window, that screen is showing; when none is, it is not known, and nothing is guessed. Code
compares the words; no model is asked.

Words are compared exactly, case included (only runs of spaces do not count): text from a
server often repeats an app's own words in another case. And one word is weak evidence:
- at one step, a screen seen by a single word is dropped when another screen is seen by
  more of its own words. The app's start screen is left out of this both ways: in a
  toolkit that draws every screen inside one, its frame (a tab bar) stays on screen around
  the others.
- in one walk, a word dropped that way is not trusted again for its screen: it is drawn,
  at least sometimes, where that screen is not.

A saved screen is read with the screen types (journey_core.screen), so this module never
depends on how a look at the phone is written to a file.
"""

import json
from functools import lru_cache
from pathlib import Path

from journey_core.screen import Observation, screen_from_dict

from journey.source import SourceMap, as_drawn


def screen_words(obs: Observation) -> set[str]:
    """The texts and descriptions the app in front draws, as compared."""
    return {as_drawn(value) for e in obs.elements if e.package == obs.foreground
            for value in (e.text, e.desc) if value}


def saved_words(path: Path) -> frozenset[str]:
    """`screen_words` of a saved look at the phone (none if it cannot be read)."""
    return _saved(path)[1]


def saved_foreground(path: Path) -> str:
    """The app in front in a saved look at the phone ("" if it cannot be read)."""
    return _saved(path)[0]


def _saved(path: Path) -> tuple[str, frozenset[str]]:
    try:
        return _saved_look(str(path), path.stat().st_mtime_ns)
    except OSError:
        return "", frozenset()


@lru_cache(maxsize=4096)
def _saved_look(path: str, _mtime: int) -> tuple[str, frozenset[str]]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        obs = screen_from_dict(raw) if isinstance(raw, dict) else None
    except (OSError, ValueError, TypeError):
        return "", frozenset()
    if obs is None:
        return "", frozenset()
    return obs.foreground or "", frozenset(screen_words(obs))


class WordReader:
    """Tells screens apart by their own words, step after step of one walk (the module's
    docstring). It remembers the words it stopped trusting, so use one a walk."""

    def __init__(self, source: SourceMap) -> None:
        self.own = {s.name: {as_drawn(t) for t in s.texts} for s in source.screens if s.texts}
        self.frames = set(source.start.split(",")) - {""}
        self.distrusted: dict[str, set[str]] = {}

    def seen(self, on_screen: set[str] | frozenset[str]) -> tuple[str, ...]:
        """The screens whose own words are among `on_screen` (from `screen_words`), sorted."""
        found = {name: (words & on_screen) - self.distrusted.get(name, set())
                 for name, words in self.own.items()}
        found = {name: words for name, words in found.items() if words}
        weighed = {name: len(words) for name, words in found.items()
                   if name not in self.frames}
        for name, count in weighed.items():
            if count == 1 and any(other != name and more > 1
                                  for other, more in weighed.items()):
                self.distrusted.setdefault(name, set()).update(found.pop(name))
        return tuple(sorted(found))


def seen_by_text(source: SourceMap, on_screen: set[str] | frozenset[str]) -> tuple[str, ...]:
    """The screens whose own words are among `on_screen` at one step, sorted. A walk reads
    its steps with one `WordReader`, which also stops trusting a word it dropped."""
    return WordReader(source).seen(on_screen)
