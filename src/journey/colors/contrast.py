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
   4.498 to 1 is under 4.5. Text counts as large when its font is about 18 points (dp
   on Android) or more, the size Android's own tools call large. That is a choice: read
   strictly, WCAG's 18 pt is 24 dp, so text between 18 and 24 dp is held here to 3 to 1
   where the strict reading asks 4.5. The font's size is worked out from how tall the ink
   is and from which letters are there: "SETTINGS" has no letter that hangs below the line
   and "see more now" none that rises above it, so the same font leaves less ink for them
   than for "Typography".
   Bold text counts as large from 14 points, but whether text is bold cannot be read
   from the screen, so text between 14 and 18 points is held to 4.5 to 1, the stricter.

Five things are left out, and said so:

- Text of a control that is switched off: the rule does not apply to inactive controls.
- The "text" of a progress bar, a slider or a picture: it is the bar's value or the
  picture's description, not letters on the screen (the platform says which classes).
- Text with something drawn over its middle (a sheet or a dialog opened on top of it):
  its pixels are the cover's, not its own. Handed on like the next one. So is the page
  beneath an open drawer, bottom sheet or dialog: the shade that darkens it is often
  painted with no element of its own, so its text would measure low. Such a layer is
  known from the elements: a bottom sheet's or a dialog's own id (on Android
  `design_bottom_sheet`, `touch_outside`, `parentPanel`), the open drawer of a drawer
  layout (Android's DrawerLayout: a child as tall as it, at one side, at least 40% as
  wide, lying over the page or named as a drawer: a two-pane screen's panes lie side by
  side), or a clickable element with no words that covers nearly the whole screen with
  something smaller drawn after it, and is not a web view or a scrolling view (a page's
  own content one taps in). The names of those ids and classes are the platform's
  (journey.platform). Then only the text
  drawn after the layer begins is measured. Known limit: a dimming with none of these signs is
  measured as it looks.
- Text whose box shows almost no contrast (under 1.5 to 1). Nearly always it is covered
  by something else (a panel opened over it); rarely it is written too faintly to see.
  Code cannot tell which, so it is not counted as a failure but handed on as "could not
  be seen in its box", for the model's review to look at.
- Text over a photo has no single background: reported as "over a picture", also for the
  review to look at. Text drawn inside an image is not seen at all.

A text field's own text (its hint, or what was typed) is measured above the line the
field draws under it, on a platform whose fields draw one, so the line's colour and
height are not taken for the letters'.

Needs Pillow. Without it `measure` returns nothing.
"""

import importlib
import importlib.util
import io
from dataclasses import asdict, dataclass
from typing import Any

from journey.colors.pixels import (
    colours_of,
    field_line,
    hex_of,
    ink_height,
    ink_of,
    letters_of,
    ratio,
)
from journey.platform import ANDROID, PlatformProfile
from journey.screen import Element

NORMAL, LARGE = 4.5, 3.0
LARGE_TEXT_POINTS = 18       # a font this size is large text: 18 dp, as Android's tools
#                              have it (WCAG's 18 pt, read strictly, is 24 dp)
# How much of a font's size the ink of a line spans, for common fonts: from the line up to
# the top of a capital, a digit or a tall letter, or only to the top of a small one; plus
# what hangs below the line.
CAP_SHARE, SMALL_SHARE, BELOW_SHARE = 0.72, 0.53, 0.21
RISES, HANGS = set("bdfhijklt"), set("gjpqy")
LARGE_TEXT_CHARS = 40        # ...in a box of one line: longer text wraps and cannot be sized
HIDDEN = 1.5                 # below this ratio nothing readable is drawn in the box
BUSY_COLOURS = 60            # more distinct colours than this: a picture, not a flat ground
MAX_BOXES = 150
# An open layer (a bottom sheet, a dialog, a drawer) the page beneath is shaded under is
# known by the platform's ids and classes (PlatformProfile: layer_ids, drawer_kinds...).
DRAWER_SHARE = 0.4           # an open drawer is at least this share of its layout's width
COVER_SHARE = 0.9            # a wordless clickable element over this share of the screen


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


def can_measure() -> bool:
    return importlib.util.find_spec("PIL") is not None


def measure(png: bytes, elements: tuple[Element, ...] | list[Element],
            points_per_pixel: float | None = None,
            platform: PlatformProfile = ANDROID) -> list[TextContrast]:
    """The contrast of every piece of text on the screen, lowest first. Empty when Pillow
    is not installed or the picture cannot be read."""
    if not can_measure() or not png:
        return []
    try:
        image = importlib.import_module("PIL.Image").open(io.BytesIO(png)).convert("RGB")
    except Exception:
        return []
    width, height = image.size
    # without the density the device reported, a typical phone of the platform is assumed
    scale = platform.units_per_pixel((width, height), points_per_pixel)[0]
    found = []
    listed = list(elements)
    place = {id(e): n for n, e in enumerate(listed)}
    under = beneath(listed, image.size, platform)
    texts = [e for e in listed if e.text.strip() and not e.password and e.enabled
             and not e.kind.endswith(platform.not_text_kinds)]
    for e in texts[:MAX_BOXES]:
        x1, y1, x2, y2 = (max(0, e.bounds[0]), max(0, e.bounds[1]),
                          min(width, e.bounds[2]), min(height, e.bounds[3]))
        if x2 - x1 < 8 or y2 - y1 < 8:
            continue
        box = image.crop((x1, y1, x2, y2))
        line = field_line(box) if e.editable and platform.underlined_fields else None
        if line is not None:
            if line[0] < 8:
                continue                         # nothing but the line: no text to see
            box = box.crop((0, 0, box.width, line[0]))   # the letters, not the line
        colours = colours_of(box)
        if len(colours) < 2:
            continue                             # nothing drawn in this box
        background = colours[0][1]
        text = " ".join(e.text.split())[:60]
        if len(colours) > BUSY_COLOURS:
            found.append(TextContrast(e.index, text, 0.0, NORMAL, True, "", hex_of(background),
                                      over_picture=True))
            continue
        ink = ink_of(colours_of(letters_of(box, background)), background)
        measured = ratio(ink, background)
        at = place[id(e)]
        one_line = "\n" not in e.text and len(e.text) <= LARGE_TEXT_CHARS
        font = ink_height(box, background) * scale / ink_share(e.text)
        needed = LARGE if one_line and font >= LARGE_TEXT_POINTS else NORMAL
        # Beneath an open drawer, sheet or dialog the page may be under a shade, or may not
        # (a panel that draws none): code cannot tell. Text that is clear enough even so is
        # measured as ever; text that is not is handed on, never failed for a shade.
        shaded = at in under and measured < needed
        if measured < HIDDEN or shaded or covered(e, listed[at + 1:]):
            found.append(TextContrast(e.index, text, shown(measured), NORMAL, True, hex_of(ink),
                                      hex_of(background), hidden=True))
            continue
        found.append(TextContrast(e.index, text, shown(measured), needed, measured >= needed,
                                  hex_of(ink), hex_of(background)))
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


def beneath(elements: list[Element], size: tuple[int, int],
            platform: PlatformProfile = ANDROID) -> set[int]:
    """The places in `elements` of what lies beneath an open drawer, bottom sheet or
    dialog: drawn before the layer began, and not a container of it. Empty when no such
    layer is open."""
    start = on_top(elements, size, platform)
    if start is None:
        return set()
    lx1, ly1, lx2, ly2 = elements[start].bounds
    return {at for at, e in enumerate(elements[:start])
            if not (e.bounds[0] <= lx1 and e.bounds[1] <= ly1
                    and e.bounds[2] >= lx2 and e.bounds[3] >= ly2)}


def on_top(elements: list[Element], size: tuple[int, int],
           platform: PlatformProfile = ANDROID) -> int | None:
    """Where the topmost open drawer, bottom sheet or dialog begins in the order the
    screen is drawn, or None: a sheet's or a dialog's own id, the open drawer of a
    drawer layout, or a shade (see `_shade`)."""
    starts = []
    for at, e in enumerate(elements):
        if e.short_id in platform.layer_ids:
            starts.append(at)
        elif e.cls.endswith(platform.drawer_kinds):
            drawer = _open_drawer(e, elements[at + 1:], platform)
            if drawer is not None:
                starts.append(at + 1 + drawer)
        elif _shade(e, at, elements, size, platform):
            starts.append(at)
    return max(starts, default=None)


def _shade(e: Element, at: int, elements: list[Element], size: tuple[int, int],
           platform: PlatformProfile) -> bool:
    """`e` is the shade one taps to close what is open: clickable, with no words, over
    nearly the whole screen, and with something smaller drawn right after it (the sheet
    or dialog it shades for). A page's own content view has that look too (an article's
    web view one taps in), so a web view or a scrolling view is never a shade.

    Whether something of the page lies under it cannot be asked: the page beneath a
    dialog is in another window, which the screen does not report."""
    screen = size[0] * size[1]
    if not (e.clickable and not e.label and screen and e.area >= COVER_SHARE * screen
            and at + 1 < len(elements)):
        return False
    if platform.is_scroller(e) or e.cls.endswith(platform.content_kinds):
        return False
    return elements[at + 1].area < e.area


def _open_drawer(layout: Element, later: list[Element], platform: PlatformProfile
                 ) -> int | None:
    """The place in `later` of the drawer layout's open drawer: as tall as the layout, at
    its left or right side, between 40% and 90% of its width, and with everything drawn
    after it in the layout lying wholly within it (its own items, never the page's). None
    when the drawer is closed: a closed drawer is not on the screen.

    A two-pane screen (a list beside a detail pane, both always shown) has that shape too,
    so the screen must also say it is a drawer: the page drawn before it reaches in under
    it (a drawer slides over the page; panes lie side by side), or it is named as one (a
    `NavigationView` on Android, an id with "drawer" in it), for when the page beneath is
    left out of what the screen reports."""
    x1, y1, x2, y2 = layout.bounds
    width = x2 - x1

    def within(e: Element, box: tuple[int, int, int, int]) -> bool:
        cx, cy = e.center
        return box[0] <= cx < box[2] and box[1] <= cy < box[3]

    for n, e in enumerate(later):
        ex1, ey1, ex2, ey2 = e.bounds
        if not within(e, layout.bounds):
            continue
        if ((ey1, ey2) != (y1, y2) or (ex1 != x1 and ex2 != x2)
                or not DRAWER_SHARE * width <= ex2 - ex1 <= 0.9 * width):
            continue
        if not all(o.bounds[0] >= ex1 and o.bounds[1] >= ey1 and o.bounds[2] <= ex2
                   and o.bounds[3] <= ey2 for o in later[n + 1:] if within(o, layout.bounds)):
            continue
        page = [o for o in later[:n] if within(o, layout.bounds)]
        if _named_drawer(e, platform) or any(_reaches_under(o, e.bounds) for o in page):
            return n
    return None


def _named_drawer(e: Element, platform: PlatformProfile) -> bool:
    """The element says it is a drawer: one of the platform's drawer panels (Android's
    `NavigationView`), or an id with "drawer" in it."""
    panel = e.cls.endswith(platform.drawer_panel_kinds)
    return panel or any(word in e.short_id.lower() for word in platform.drawer_id_words)


def _reaches_under(o: Element, box: tuple[int, int, int, int]) -> bool:
    """`o` lies partly beneath `box`: it overlaps it, and is not a container of it."""
    ox1, oy1, ox2, oy2 = o.bounds
    contains = ox1 <= box[0] and oy1 <= box[1] and ox2 >= box[2] and oy2 >= box[3]
    overlaps = min(ox2, box[2]) > max(ox1, box[0]) and min(oy2, box[3]) > max(oy1, box[1])
    return overlaps and not contains
