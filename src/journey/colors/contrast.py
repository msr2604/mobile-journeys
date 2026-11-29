"""Is the text on a screen readable? Contrast measured from the screenshot's own pixels.

WCAG 2.2 (1.4.3 Contrast, Minimum) asks for a contrast ratio of at least 4.5 to 1 between
text and what is behind it, and 3 to 1 for large text. The ratio is arithmetic on two
colours, so it is measured here by code, not judged by a model:

1. For each piece of text the screen reports, cut its box out of the screenshot.
2. The background is the colour most of the box has.
3. The text colour is the contrast that the strongest few pixels of the box reach together
   (the middle of the letters; no single shade of their soft edges covers much). Similar
   shades are counted together, but the ratio is worked out from their true colour.
4. The ratio of the two is compared with the rule, as measured, not after rounding:
   4.498 to 1 is under 4.5. Text counts as large when its font is about 18 points or
   more. The font's size is worked out from how tall the ink is and from which letters
   are there: "SETTINGS" has no letter that hangs below the line and "see more now" none
   that rises above it, so the same font leaves less ink for them than for "Typography".
   Bold text counts as large from 14 points, but whether text is bold cannot be read
   from the screen, so text between 14 and 18 points is held to 4.5 to 1, the stricter.

Four things are left out, and said so:

- Text of a control that is switched off: the rule does not apply to inactive controls.
- Text with something drawn over its middle (a sheet or a dialog opened on top of it):
  its pixels are the cover's, not its own. Handed on like the next one. Known limit: a
  dimming that is painted with no element of its own (the shade beside an open drawer)
  cannot be seen in the screen's elements, and text under it is measured as it looks.
- Text whose box shows almost no contrast (under 1.5 to 1). Nearly always it is covered
  by something else (a panel opened over it); rarely it is written too faintly to see.
  Code cannot tell which, so it is not counted as a failure but handed on as "could not
  be seen in its box", for the model's review to look at.
- Text over a photo has no single background: reported as "over a picture", also for the
  review to look at. Text drawn inside an image is not seen at all.

Needs Pillow. Without it `measure` returns nothing.
"""

import importlib
import importlib.util
import io
from dataclasses import asdict, dataclass
from typing import Any

from journey.screen import Element

NORMAL, LARGE = 4.5, 3.0
LARGE_TEXT_POINTS = 18       # a font this size is large text (WCAG: 18 pt, or 14 pt bold)
# How much of a font's size the ink of a line spans, for common fonts: from the line up to
# the top of a capital, a digit or a tall letter, or only to the top of a small one; plus
# what hangs below the line.
CAP_SHARE, SMALL_SHARE, BELOW_SHARE = 0.72, 0.53, 0.21
RISES, HANGS = set("bdfhijklt"), set("gjpqy")
LARGE_TEXT_CHARS = 40        # ...in a box of one line: longer text wraps and cannot be sized
PHONE_WIDTH = 400            # points: a typical phone, used when the density is unknown
MIN_SHARE = 0.004            # the strongest pixels making up this share of the box are the text
HIDDEN = 1.5                 # below this ratio nothing readable is drawn in the box
BUSY_COLOURS = 60            # more distinct colours than this: a picture, not a flat ground
MAX_BOXES = 150
RGB = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class TextContrast:
    index: int               # the element
    text: str
    ratio: float             # 0.0 when the text is over a picture
    needed: float
    passes: bool
    text_colour: str         # "#rrggbb"
    background: str
    over_picture: bool = False
    hidden: bool = False     # almost no contrast in its box: covered, or too faint to see

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def luminance(colour: RGB) -> float:
    """Relative luminance, as WCAG defines it."""
    def channel(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in colour)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: RGB, b: RGB) -> float:
    """The WCAG contrast ratio of two colours, from 1 (the same) to 21 (black on white)."""
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def can_measure() -> bool:
    return importlib.util.find_spec("PIL") is not None


def measure(png: bytes, elements: tuple[Element, ...] | list[Element],
            points_per_pixel: float | None = None) -> list[TextContrast]:
    """The contrast of every piece of text on the screen, lowest first. Empty when Pillow
    is not installed or the picture cannot be read."""
    if not can_measure() or not png:
        return []
    try:
        image = importlib.import_module("PIL.Image").open(io.BytesIO(png)).convert("RGB")
    except Exception:
        return []
    width, height = image.size
    # a phone is about 400 points across its shorter side, whichever way it is held
    scale = points_per_pixel or PHONE_WIDTH / min(width, height)
    found = []
    listed = list(elements)
    place = {id(e): n for n, e in enumerate(listed)}
    texts = [e for e in listed if e.text.strip() and not e.password and e.enabled]
    for e in texts[:MAX_BOXES]:
        x1, y1, x2, y2 = (max(0, e.bounds[0]), max(0, e.bounds[1]),
                          min(width, e.bounds[2]), min(height, e.bounds[3]))
        if x2 - x1 < 8 or y2 - y1 < 8:
            continue
        box = image.crop((x1, y1, x2, y2))
        colours = _colours(box)
        if len(colours) < 2:
            continue                             # nothing drawn in this box
        background = colours[0][1]
        text = " ".join(e.text.split())[:60]
        if len(colours) > BUSY_COLOURS:
            found.append(TextContrast(e.index, text, 0.0, NORMAL, True, "", _hex(background),
                                      over_picture=True))
            continue
        ink = _ink(_colours(_letters(box, background)), background)
        measured = ratio(ink, background)
        if measured < HIDDEN or covered(e, listed[place[id(e)] + 1:]):
            found.append(TextContrast(e.index, text, shown(measured), NORMAL, True, _hex(ink),
                                      _hex(background), hidden=True))
            continue
        one_line = "\n" not in e.text and len(e.text) <= LARGE_TEXT_CHARS
        font = _ink_height(box, background) * scale / ink_share(e.text)
        needed = LARGE if one_line and font >= LARGE_TEXT_POINTS else NORMAL
        found.append(TextContrast(e.index, text, shown(measured), needed, measured >= needed,
                                  _hex(ink), _hex(background)))
    return sorted(found, key=lambda c: (c.over_picture or c.hidden, c.ratio))


def shown(value: float) -> float:
    """A ratio as it is written: cut to two places, never rounded up, so that a ratio
    under the rule never reads as meeting it (2.998 is written 2.99, not 3.0)."""
    return int(value * 100) / 100


def ink_share(text: str) -> float:
    """The share of the font's size that the ink of this text spans, top to bottom."""
    letters = [c for c in text if c.isalpha() or c.isdigit()]
    latin = [c for c in letters if c.isascii()]
    if not latin or len(latin) < len(letters) / 2:
        return CAP_SHARE + BELOW_SHARE           # another script: about its full height
    tall = any(c.isupper() or c.isdigit() or c in RISES for c in latin)
    return (CAP_SHARE if tall else SMALL_SHARE) + (BELOW_SHARE if HANGS & set(latin) else 0.0)


def covered(e: Element, later: list[Element]) -> bool:
    """Something drawn after `e` lies over its middle, and is not a part of it."""
    cx, cy = e.center
    x1, y1, x2, y2 = e.bounds
    for o in later:
        ox1, oy1, ox2, oy2 = o.bounds
        inside = ox1 >= x1 and oy1 >= y1 and ox2 <= x2 and oy2 <= y2
        if not inside and o.area > 0 and ox1 <= cx < ox2 and oy1 <= cy < oy2:
            return True
    return False


def _letters(box: Any, background: RGB) -> Any:
    """The part of the box the letters are in. A short word in a row as wide as the screen
    covers so little of it that "the strongest share of the pixels" would be the letters'
    soft edges, not their strokes; within the letters' own box it is the strokes."""
    chops = importlib.import_module("PIL.ImageChops")
    plain = importlib.import_module("PIL.Image").new("RGB", box.size, background)
    differs = chops.difference(box, plain).convert("L").point(lambda v: 255 if v > 24 else 0)
    bounds = differs.getbbox()
    return box.crop(bounds) if bounds else box


def _ink(colours: list[tuple[int, RGB]], background: RGB) -> RGB:
    """The colour of the letters: the contrast that the strongest `MIN_SHARE` of the
    pixels reach, in the letters' own box. Letters are drawn with soft edges in many
    shades, so no single shade covers much; taken together, the strongest of them are the
    middle of the strokes.

    Known limit: a text that shares its box with something darker (an icon beside a
    label) is measured by that. The review hands such boxes to the model as well."""
    total = sum(n for n, _ in colours)
    need = max(3, MIN_SHARE * total)
    seen = 0
    ranked = sorted((item for item in colours if item[1] != background),
                    key=lambda item: -ratio(item[1], background))
    for count, colour in ranked:
        seen += count
        if seen >= need:
            return colour
    return ranked[-1][1] if ranked else background


def _ink_height(box: Any, background: RGB) -> int:
    """How tall the letters are, in pixels: the rows of the box that hold anything clearly
    different from the background. For one line of text that is close to its size."""
    chops = importlib.import_module("PIL.ImageChops")
    plain = importlib.import_module("PIL.Image").new("RGB", box.size, background)
    differs = chops.difference(box, plain).convert("L").point(lambda v: 255 if v > 48 else 0)
    bounds = differs.getbbox()
    return bounds[3] - bounds[1] if bounds else 0


def _colours(box: Any) -> list[tuple[int, RGB]]:
    """The box's colours, most common first. Near-identical shades are counted together
    (32 levels a channel), and each group is given its true average colour, so a ratio
    worked out from it is not shifted by the grouping."""
    groups: dict[RGB, list[int]] = {}
    for count, (r, g, b) in box.getcolors(maxcolors=box.width * box.height) or []:
        group = groups.setdefault((r >> 3, g >> 3, b >> 3), [0, 0, 0, 0])
        group[0] += count
        group[1] += r * count
        group[2] += g * count
        group[3] += b * count
    merged = [(n, (round(r / n), round(g / n), round(b / n))) for n, r, g, b in groups.values()]
    return sorted(merged, key=lambda item: -item[0])


def _hex(colour: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*colour)
