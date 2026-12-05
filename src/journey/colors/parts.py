"""Can people see the parts of a screen that are not text? Contrast measured from the pixels.

WCAG 2.2 (1.4.11 Non-text Contrast) asks for 3 to 1 between the parts of a control that
people need to see to use it and what is next to them. Text has its own rule and its own
measure (journey.colors.contrast); this is the rest, for the two kinds of part that can be
measured without guessing what a designer meant:

- An icon: a control people tap that has no words of its own (search, share, back, a
  close cross). Its drawing is measured against the background in its own box, the same
  way the letters of a text are.
- The edge of a text field: where to type. The field is measured against the screen just
  outside it, by its fill, its border, or the line under its text, whichever stands out
  more. The line is found where it is drawn, on the field's edge or a few pixels above it.

An icon below 3 to 1 fails. A text field whose edge is below it is one to look at, not a
failure: the rule asks for an edge only when people need it to tell that it is a field, and
a field's hint text or a search bar's place on the screen often does that. A field that
draws no edge of its own at all (a bare field inside a search bar's pill) is not measured:
the rule does not ask a field to have an edge, and what shows it is the pill around it.

A part with something drawn over it (a panel, a sheet, a menu) is not measured: what is in
its box is the thing on top. The screen's elements come in the order they are drawn, so an
element later in the list that lies over the middle of the part, and is not inside it, is
on top of it. Nor is a part beneath an open drawer, bottom sheet or dialog, whose shade often
has no element of its own (journey.colors.contrast says how such a layer is known).

Left to the model's eye, and said so: a switch's or a checkbox's state, a selected tab,
the outline of a button with words on it (its words already say what it is), and anything
over a photo.

Input: one screenshot and the screen's elements. Needs Pillow; without it, nothing.
"""

import importlib
import io
from dataclasses import asdict, dataclass
from typing import Any

from journey.colors.contrast import BUSY_COLOURS, beneath, can_measure, covered, shown
from journey.colors.pixels import RGB, colours_of, field_line, hex_of, ink_of, letters_of, ratio
from journey.platform import ANDROID, PlatformProfile
from journey.screen import Element

NEEDED = 3.0                 # WCAG 1.4.11
ICON, FIELD = "icon", "field"
EDGE = 4                     # pixels: the ring just outside a part, and its own border
MIN_SIDE = 12                # smaller than this is not a part one can measure
ICON_MAX_SHARE = 0.25        # an icon is no wider or taller than this share of the screen
NOTHING_DRAWN = 1.15         # below this ratio nothing is drawn: the box is empty
BORDER_SHARE = 0.1           # a border covers at least this share of a field's edge ring
MAX_PARTS = 80


@dataclass(frozen=True, slots=True)
class PartContrast:
    index: int               # the element
    kind: str                # "icon" or "field"
    name: str                # what it is called, for a person to find it
    ratio: float
    needed: float
    passes: bool
    colour: str              # the icon's drawing, or the field's fill or border: "#rrggbb"
    background: str          # what it is measured against

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def measure_parts(png: bytes, elements: tuple[Element, ...] | list[Element],
                  platform: PlatformProfile = ANDROID) -> list[PartContrast]:
    """The contrast of every icon and every text field on the screen, lowest first.
    Empty when Pillow is not installed or the picture cannot be read."""
    if not can_measure() or not png or not elements:
        return []
    try:
        image = importlib.import_module("PIL.Image").open(io.BytesIO(png)).convert("RGB")
    except Exception:
        return []
    found: list[PartContrast] = []
    listed = list(elements)
    under = beneath(listed, image.size, platform)
    for at, e in enumerate(listed):
        if len(found) >= MAX_PARTS:
            break
        kind = _kind(e, image.size)
        if not kind or covered(e, listed[at + 1:]):
            continue
        measured = (_icon(image, e) if kind == ICON
                    else _field(image, e, platform.underlined_fields))
        if measured is not None:
            value, colour, background = measured
            if at in under and value < NEEDED:
                continue                         # beneath an open layer: maybe shaded
                #                                  (see contrast.measure); never failed
            found.append(PartContrast(e.index, kind, _name(e), shown(value), NEEDED,
                                      value >= NEEDED, hex_of(colour), hex_of(background)))
    return sorted(found, key=lambda p: p.ratio)


def _kind(e: Element, size: tuple[int, int]) -> str:
    if not e.enabled or e.password:
        return ""
    x1, y1, x2, y2 = e.bounds
    width, height = x2 - x1, y2 - y1
    if width < MIN_SIDE or height < MIN_SIDE:
        return ""
    if e.editable:
        return FIELD
    no_words = not e.text.strip() and not any(t.strip() for t in e.child_text)
    small = width <= size[0] * ICON_MAX_SHARE and height <= size[1] * ICON_MAX_SHARE
    if (e.clickable or e.long_clickable) and no_words and small and not e.checkable:
        return ICON
    return ""


def _name(e: Element) -> str:
    named = e.desc.strip() or e.text.strip() or e.short_id
    return " ".join((named or f"no name ({e.kind})").split())[:60]


def _box(image: Any, e: Element) -> Any | None:
    width, height = image.size
    x1, y1 = max(0, e.bounds[0]), max(0, e.bounds[1])
    x2, y2 = min(width, e.bounds[2]), min(height, e.bounds[3])
    if x2 - x1 < MIN_SIDE or y2 - y1 < MIN_SIDE:
        return None
    return image.crop((x1, y1, x2, y2))


def _icon(image: Any, e: Element) -> tuple[float, RGB, RGB] | None:
    """The drawing in the icon's box against the box's own background, measured as the
    letters of a text are: the strongest few of its pixels, not its soft edges."""
    box = _box(image, e)
    if box is None:
        return None
    colours = colours_of(box)
    if len(colours) < 2 or len(colours) > BUSY_COLOURS:
        return None                          # nothing drawn, or a photo: not measurable
    background = colours[0][1]
    ink = ink_of(colours_of(letters_of(box, background)), background)
    value = ratio(ink, background)
    return None if value < NOTHING_DRAWN else (value, ink, background)


def _field(image: Any, e: Element, underlined: bool = True) -> tuple[float, RGB, RGB] | None:
    """The field against the screen just outside it: by its fill, by a border drawn along
    its edge, or by the line it draws under its text (`underlined`: on a platform whose
    fields draw one), whichever stands out more. The line is looked for where it is: a
    classic Android field draws it a few pixels above the bottom of its box, not on it,
    where the ring along the edge would miss it. None when none of the three stands out
    at all: the field draws no edge of its own, and there is nothing to measure."""
    width, height = image.size
    x1, y1, x2, y2 = e.bounds
    outside = _merge([image.crop(r) for r in _ring(x1 - EDGE, y1 - EDGE, x2 + EDGE, y2 + EDGE,
                                                   width, height)])
    inside = _box(image, e)
    if not outside or inside is None:
        return None
    around = outside[0][1]
    inset = max(EDGE, min(inside.size) // 6)
    middle = inside.crop((inset, inset, inside.width - inset, inside.height - inset))
    fill = colours_of(middle)[0][1] if middle.width > 0 and middle.height > 0 else around
    edge = _merge([image.crop(r) for r in _ring(x1, y1, x2, y2, width, height)])
    total = sum(n for n, _ in edge) or 1
    border = max((c for n, c in edge if n >= BORDER_SHARE * total),
                 key=lambda c: ratio(c, around), default=around)
    line = field_line(inside) if underlined else None
    underline = line[1] if line is not None else around
    best = max((fill, border, underline), key=lambda c: ratio(c, around))
    value = ratio(best, around)
    return None if value < NOTHING_DRAWN else (value, best, around)


def _ring(x1: int, y1: int, x2: int, y2: int, width: int, height: int
          ) -> list[tuple[int, int, int, int]]:
    """Four strips EDGE pixels deep along the inside of the rectangle, kept on screen."""
    x1, y1, x2, y2 = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
    if x2 - x1 <= 2 * EDGE or y2 - y1 <= 2 * EDGE:
        return []
    return [(x1, y1, x2, y1 + EDGE), (x1, y2 - EDGE, x2, y2),
            (x1, y1 + EDGE, x1 + EDGE, y2 - EDGE), (x2 - EDGE, y1 + EDGE, x2, y2 - EDGE)]


def _merge(boxes: list[Any]) -> list[tuple[int, RGB]]:
    """The colours of several boxes together, most common first."""
    counts: dict[RGB, int] = {}
    for box in boxes:
        for n, colour in colours_of(box):
            counts[colour] = counts.get(colour, 0) + n
    return sorted(((n, c) for c, n in counts.items()), key=lambda item: -item[0])
