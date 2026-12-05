"""What is on a phone's screen, as plain data: the elements a screen reader gets, and one
look at the phone (`Observation`).

This module depends on nothing else in journey, on purpose. The guard (journey.safety),
the explorer and every device adapter speak in these types, so any of them can be taken
out of journey with this one file and nothing more.

It says nothing of one platform: how an id the app gave its own control is written, which
classes scroll, which packages are the system's are in the platform profiles
(journey.platform), and the functions here that need one are handed it.

Takes in:   a screen as a device adapter reads it, or as a walk saved it (a dict)
Gives back: `Element`s and an `Observation`; what kind of screen it is, its fingerprint,
            its texts
Depends on: nothing else in journey
"""

import hashlib
from collections.abc import Callable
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
    owner: int = -1                             # the control that reads this element's text
    #                                             out as part of its own name; -1 for none
    @property
    def label(self) -> str:
        own = (self.desc or self.text).strip()
        return own or " ".join(dict.fromkeys(t for t in self.child_text if t)).strip()

    @property
    def kind(self) -> str:
        """The short name of its class: "android.widget.Button" -> "Button"."""
        return self.cls.rsplit(".", 1)[-1]

    @property
    def short_id(self) -> str:
        """Its id without what comes before the last "/": "org.wikipedia:id/search" ->
        "search". An id with no "/" is returned whole."""
        return self.resource_id.rsplit("/", 1)[-1]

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
    keyboard_top: int = 0                        # where the keyboard begins, in pixels from
    #                                              the top; 0 when hidden or not known
    units_per_pixel: float | None = None         # how many device-independent units (dp on
    #                                              Android, points on iOS) one pixel is, as
    #                                              the device reports it; None when not known
    overlays: tuple[Element, ...] = ()           # what other packages' windows show over the
    #                                              window in front (a notification, a pop-up):
    #                                              never listed, kept so that the guard can
    #                                              refuse a touch that would land on one


def screen_to_dict(obs: Observation) -> dict[str, object]:
    """A look at the phone as plain data (without the picture), for saving."""
    return {"foreground": obs.foreground, "size": list(obs.size), "keyboard": obs.keyboard,
            "keyboard_top": obs.keyboard_top, "units_per_pixel": obs.units_per_pixel,
            "elements": [asdict(e) for e in obs.elements],
            "overlays": [asdict(e) for e in obs.overlays]}


def screen_from_dict(raw: dict[str, Any], png: bytes = b"") -> Observation:
    """The look saved by `screen_to_dict`, with its picture when one is given. A look
    saved before the density was kept loads with `units_per_pixel` None."""
    known = {f.name for f in fields(Element)}

    def read(items: list[dict[str, Any]]) -> tuple[Element, ...]:
        out = []
        for item in items:
            data = {k: v for k, v in item.items() if k in known}
            data["bounds"] = tuple(data.get("bounds", (0, 0, 0, 0)))
            out.append(Element(**data))
        return tuple(out)

    width, height = raw.get("size", (0, 0))
    return Observation(png=png, elements=read(raw.get("elements", [])),
                       overlays=read(raw.get("overlays", [])),
                       foreground=str(raw.get("foreground", "")), size=(int(width), int(height)),
                       keyboard=bool(raw.get("keyboard", False)),
                       keyboard_top=int(raw.get("keyboard_top", 0) or 0),
                       units_per_pixel=_positive(raw.get("units_per_pixel")))


def _positive(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        return None
    return float(value)


GREW = 1.1                   # a text box this much taller than before has grown
MIN_TEXTS = 3                # fewer texts than this found on both screens: cannot be told


def text_grew(before: Observation, after: Observation) -> bool | None:
    """Did text get bigger from `before` to `after`, two looks at the same screen (the
    second with a larger text size)? Measured on the texts both have: the same words in
    an element of the same id. True when any of them stands in a taller box, False when
    none does, None when too few texts can be found on both to say."""
    def texts(obs: Observation) -> dict[tuple[str, str], int]:
        found: dict[tuple[str, str], int] = {}
        twice: set[tuple[str, str]] = set()
        for e in obs.elements:
            key = (e.resource_id, " ".join(e.text.split()))
            if not key[1] or e.area <= 0:
                continue
            if key in found:
                twice.add(key)                   # which one is which cannot be told
            found[key] = e.bounds[3] - e.bounds[1]
        return {key: height for key, height in found.items() if key not in twice}

    was, now = texts(before), texts(after)
    both = [key for key in was if key in now]
    if len(both) < MIN_TEXTS:
        return None
    return any(now[key] >= was[key] * GREW for key in both)


MIN_IDS = 2                  # with fewer distinct ids than this, ids cannot tell screens apart
GRID = (4, 8)                # where a control sits, coarsely: columns across, rows down


def kind_of(elements: list[Element] | tuple[Element, ...]) -> str:
    """A fingerprint of what *kind* of screen this is: which kinds of controls, with which
    ids, ignoring every text. Two articles share one; an article and the settings do not.
    Used to notice a screen not seen before, and to judge each kind of screen once, on any
    platform, without a model.

    Apps built without ids (many Compose, Flutter and React Native screens) would all look
    alike by that measure. For a screen with fewer than `MIN_IDS` ids the fingerprint
    also takes in where each control sits, coarsely, and roughly how much text there is.
    Still no words: the same screen in another language is the same kind."""
    shown = [e for e in elements if e.area > 0]
    parts = sorted({f"{e.kind}|{e.resource_id}" for e in shown
                    if e.resource_id or e.clickable or e.editable})
    if len({e.resource_id for e in shown if e.resource_id}) < MIN_IDS:
        right = max((e.bounds[2] for e in shown), default=1) or 1
        bottom = max((e.bounds[3] for e in shown), default=1) or 1
        for e in shown:
            if e.clickable or e.editable or e.checkable:
                x, y = e.center
                parts.append(f"{e.kind}@{min(GRID[0] - 1, x * GRID[0] // right)},"
                             f"{min(GRID[1] - 1, y * GRID[1] // bottom)}")
        texts = sum(1 for e in shown if e.text.strip() and not e.clickable)
        parts.append(f"texts~{0 if not texts else 1 if texts <= 3 else 2 if texts <= 10 else 3}")
    return hashlib.sha1("\n".join(parts).encode(), usedforsecurity=False).hexdigest()[:12]


SAME_FRAME = 0.85            # share of own ids two looks must have in common to be one frame
OwnId = Callable[[str], bool]   # is this id one the app gave its own control? A platform
#                                 profile says (journey.platform: `is_own_id`)


def own_ids(elements: list[Element] | tuple[Element, ...], is_own: OwnId) -> frozenset[str]:
    """The ids the app itself gave its controls. A web page shown inside the app has ids
    too (its headings, its footnotes), and they change as it scrolls: those are content."""
    return frozenset(e.resource_id for e in elements if e.area > 0 and is_own(e.resource_id))


def frame_of(elements: list[Element] | tuple[Element, ...], is_own: OwnId) -> str:
    """A fingerprint of the app's own frame of a screen: its own ids, without what a web
    page inside it shows. An article is one frame however far it is scrolled; the same
    article with its contents drawer open is another. A screen with no ids of the app's
    own falls back to `kind_of`."""
    ids = own_ids(elements, is_own)
    if len(ids) < MIN_IDS:
        return kind_of(elements)
    return hashlib.sha1("\n".join(sorted(ids)).encode(), usedforsecurity=False).hexdigest()[:12]


def same_frame(a: list[Element] | tuple[Element, ...],
               b: list[Element] | tuple[Element, ...], is_own: OwnId) -> bool:
    """Do two looks show the same screen? The same frame; or nearly all the same ids of
    the app's own (larger text pushes a few controls off the screen)."""
    if frame_of(a, is_own) == frame_of(b, is_own):
        return True
    ids_a, ids_b = own_ids(a, is_own), own_ids(b, is_own)
    both = ids_a | ids_b
    return bool(both) and len(ids_a & ids_b) / len(both) >= SAME_FRAME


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


def structure(elements: list[Element] | tuple[Element, ...]) -> str:
    """What kind of screen this is: the same as `kind_of`, by the name the explorer uses."""
    return kind_of(elements)


def signature(elements: list[Element] | tuple[Element, ...]) -> str:
    """A short fingerprint of what is on screen, to notice "that changed nothing"."""
    parts = sorted(f"{e.kind}|{e.resource_id}|{e.label[:24]}|{e.checked}"
                   for e in elements if e.area > 0)
    return hashlib.sha1("\n".join(parts).encode(), usedforsecurity=False).hexdigest()[:12]
