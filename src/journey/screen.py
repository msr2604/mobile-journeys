"""What is on a phone's screen, as plain data: the elements a screen reader gets, and one
look at the phone (`Observation`).

This module depends on nothing else in journey, on purpose. The guard (journey.safety),
the explorer and every device adapter speak in these types, so any of them can be taken
out of journey with this one file and nothing more.
"""

import hashlib
from dataclasses import asdict, dataclass, field, fields
from typing import Any


@dataclass(slots=True)
class Element:
    """One node of the screen as a screen reader would get it."""

    index: int
    cls: str
    text: str = ""
    desc: str = ""
    resource_id: str = ""
    package: str = ""
    bounds: tuple[int, int, int, int] = (0, 0, 0, 0)
    clickable: bool = False
    long_clickable: bool = False
    scrollable: bool = False
    checkable: bool = False
    checked: bool = False
    enabled: bool = True
    focused: bool = False
    focusable: bool = False                     # a keyboard or a switch can move to it
    password: bool = False
    selected: bool = False
    editable: bool = False
    in_list: bool = False                       # a row or card inside a scrolling list
    child_text: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        own = (self.desc or self.text).strip()
        return own or " ".join(dict.fromkeys(t for t in self.child_text if t)).strip()

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2

    @property
    def area(self) -> int:
        x1, y1, x2, y2 = self.bounds
        return max(0, x2 - x1) * max(0, y2 - y1)

    @property
    def actionable(self) -> bool:
        return self.enabled and self.area > 0 and (
            self.clickable or self.long_clickable or self.scrollable or self.editable)

    def contains(self, x: int, y: int) -> bool:
        x1, y1, x2, y2 = self.bounds
        return x1 <= x <= x2 and y1 <= y <= y2


@dataclass(frozen=True, slots=True)
class Observation:
    """One look at the phone."""

    png: bytes                                   # empty for a glance without a picture
    elements: tuple[Element, ...]
    foreground: str                              # package of the window in front
    size: tuple[int, int]                        # screen width, height in pixels
    keyboard: bool = False


def screen_to_dict(obs: Observation) -> dict[str, object]:
    """A look at the phone as plain data (without the picture), for saving."""
    return {"foreground": obs.foreground, "size": list(obs.size), "keyboard": obs.keyboard,
            "elements": [asdict(e) for e in obs.elements]}


def screen_from_dict(raw: dict[str, Any], png: bytes = b"") -> Observation:
    """The look saved by `screen_to_dict`, with its picture when one is given."""
    known = {f.name for f in fields(Element)}
    elements = []
    for item in raw.get("elements", []):
        data = {k: v for k, v in item.items() if k in known}
        data["bounds"] = tuple(data.get("bounds", (0, 0, 0, 0)))
        elements.append(Element(**data))
    width, height = raw.get("size", (0, 0))
    return Observation(png=png, elements=tuple(elements),
                       foreground=str(raw.get("foreground", "")), size=(int(width), int(height)),
                       keyboard=bool(raw.get("keyboard", False)))


def kind_of(elements: list[Element] | tuple[Element, ...]) -> str:
    """A fingerprint of what *kind* of screen this is: which kinds of controls, with which
    ids, ignoring every text. Two articles share one; an article and the settings do not.
    Used to notice a screen not seen before, and to judge each kind of screen once, on any
    platform, without a model."""
    parts = sorted({f"{e.cls.rsplit('.', 1)[-1]}|{e.resource_id}" for e in elements
                    if e.area > 0 and (e.resource_id or e.clickable or e.editable)})
    return hashlib.sha1("\n".join(parts).encode(), usedforsecurity=False).hexdigest()[:12]


MAX_TEXTS = 150
MAX_TEXT_CHARS = 200


def texts_of(elements: tuple[Element, ...] | list[Element]) -> list[str]:
    """The distinct texts a screen shows, in order, each cut to a readable length."""
    seen: dict[str, None] = {}
    for e in elements:
        for raw in (e.text, e.desc):
            words = " ".join(raw.split())[:MAX_TEXT_CHARS]
            if words:
                seen.setdefault(words)
    return list(seen)[:MAX_TEXTS]
