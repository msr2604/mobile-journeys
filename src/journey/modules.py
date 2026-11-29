"""The modules journey comes with, and how one is picked by name.

This is the one place that knows every module. Each module lives in a package of its own
and follows journey.module; nothing here is needed to use one alone. To add a module,
write its package and add it to `ALL`.

A pick is a module, optionally with the walk it should judge after a colon:

    colours              the colour check on the light walk
    colours:dark         the same check on a walk made in dark mode
    localization:fr      the localization check on a walk made with the app in French

With nothing named, the modules that judge the light walk run (`picks()`): they need
nothing more from the phone.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from journey.colors import COLOURS
from journey.errors import ConfigError
from journey.keys import KEYS
from journey.layout import LAYOUT
from journey.localization import LOCALIZATION
from journey.module import LIGHT, Module
from journey.motion import MOTION
from journey.screenreader import BY_EAR, READER
from journey.words import WORDS

VALUE = re.compile(r"[A-Za-z0-9]+(-[A-Za-z0-9]+)*")       # what may follow a colon: fr, pt-BR
# ...and for a language, a language tag: the same shape the phone is asked with
# (journey.device.conditions.LANGUAGE_TAG), so that "french" is refused when it is typed,
# not after a walk was made for it
LANGUAGE_VALUE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*")

ALL: tuple[Module, ...] = (READER, BY_EAR, KEYS, COLOURS, LAYOUT, MOTION, WORDS, LOCALIZATION)


@dataclass(frozen=True, slots=True)
class Pick:
    """One module, and the walk whose material it is to judge."""

    module: Module
    walk: str                    # "light", "dark", "language=fr"

    @property
    def key(self) -> str:
        """The name results are filed under: "colours", "colours:dark", "localization:fr"."""
        if self.walk == self.module.walk:
            return self.module.key
        return f"{self.module.key}:{self.walk.partition('=')[2] or self.walk}"

    @property
    def options(self) -> dict[str, str]:
        """What the walk's name says: "language=fr" gives {"language": "fr"}."""
        name, _, value = self.walk.partition("=")
        return {name: value} if value else {}

    @property
    def label(self) -> str:
        if self.walk == self.module.walk:
            return self.module.label
        return f"{self.module.label} ({self.walk.partition('=')[2] or self.walk})"


def find(key: str) -> Module:
    for module in ALL:
        if module.key == key:
            return module
    raise ConfigError(f"unknown module {key!r}; known: {', '.join(m.key for m in ALL)}")


def pick(text: str) -> Pick:
    """A pick from its name: "colours", "colours:dark", "localization:fr"."""
    key, _, variant = text.strip().partition(":")
    module = find(key)
    takes_value = [w for w in module.walks if w.endswith("=")]
    if not variant:
        if module.walk.endswith("="):
            raise ConfigError(f"{key} needs a value after a colon, for example "
                              f"{key}:fr ({module.walk.rstrip('=')})")
        return Pick(module, module.walk)
    if variant in module.walks:
        return Pick(module, variant)
    if takes_value:
        shape = LANGUAGE_VALUE if takes_value[0] == "language=" else VALUE
        if not shape.fullmatch(variant):
            raise ConfigError(f"{variant!r} is not a value for {key}; use one like "
                              f"{key}:fr or {key}:pt-BR")
        return Pick(module, takes_value[0] + variant)
    raise ConfigError(f"{key} cannot judge a {variant!r} walk; it takes: "
                      f"{', '.join(module.walks)}")


def picks(text: str = "") -> list[Pick]:
    """Picks from a comma-separated list, each once, in the order given.

    Nothing named: the modules that judge the light walk, so no extra walk is made.
    "all": those, and every module that needs a walk of its own, on every walk it can
    judge. A module marked opt-in (the walk by ear, localization) runs only when named."""
    names = [n for n in (part.strip() for part in text.split(",")) if n]
    if not names:
        return [Pick(m, m.walk) for m in ALL if not m.opt_in and m.walk == LIGHT]
    chosen: dict[str, Pick] = {}
    for name in names:                           # "all" may stand beside others: all,by-ear
        for p in (_everything() if name == "all" else [pick(name)]):
            chosen.setdefault(p.key, p)
    return list(chosen.values())


def _everything() -> list[Pick]:
    return [Pick(m, walk) for m in ALL if not m.opt_in
            for walk in m.walks if not walk.endswith("=")]


def rules() -> Mapping[str, Mapping[str, tuple[str, ...]]]:
    """For each module, the WCAG rules each of its kinds of finding bears on."""
    return {m.key: m.rules for m in ALL if m.rules}


def catalogue() -> list[dict[str, object]]:
    """Every module, described for a person choosing: what the dashboard and
    `journey modules` show."""
    return [m.info() for m in ALL]
