"""Plain arithmetic on a screenshot's pixels, shared by the text measure (`contrast.py`)
and the icon and field measure (`parts.py`): the WCAG contrast of two colours, the
colours of a box, the colour and height of the letters in it, and the line a text field
draws under its text.

A box is a Pillow image (Pillow is loaded only when a box is handed in).
"""

import importlib
from typing import Any

RGB = tuple[int, int, int]
MIN_SHARE = 0.004            # the strongest pixels making up this share of the box are the text
LINE_SHARE = 0.8             # a line under a field's text crosses at least this share of it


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


def field_line(box: Any) -> tuple[int, RGB] | None:
    """The line a text field draws under its text, wherever it is: on the field's edge or
    a few pixels above it (a classic Android field draws its underline inset). The lowest
    band of rows, in the bottom third of the box, that one colour other than the field's
    own crosses almost from side to side. Its first row, and its colour that stands out
    most from the field's; None when there is no such line."""
    width, height = box.size
    if width < 8 or height < 8:
        return None
    fill = colours_of(box)[0][1]
    top, colour = -1, fill
    for y in range(height - 1, height - 1 - height // 3, -1):
        n, main = colours_of(box.crop((0, y, width, y + 1)))[0]
        if n >= LINE_SHARE * width and _group(main) != _group(fill):
            top = y
            colour = max((colour, main), key=lambda c: ratio(c, fill))
        elif top >= 0:
            break                                # the line has ended
    return (top, colour) if top >= 0 else None


def _group(colour: RGB) -> RGB:
    return colour[0] >> 3, colour[1] >> 3, colour[2] >> 3


def letters_of(box: Any, background: RGB) -> Any:
    """The part of the box the letters are in. A short word in a row as wide as the screen
    covers so little of it that "the strongest share of the pixels" would be the letters'
    soft edges, not their strokes; within the letters' own box it is the strokes."""
    chops = importlib.import_module("PIL.ImageChops")
    plain = importlib.import_module("PIL.Image").new("RGB", box.size, background)
    differs = chops.difference(box, plain).convert("L").point(lambda v: 255 if v > 24 else 0)
    bounds = differs.getbbox()
    return box.crop(bounds) if bounds else box


def ink_of(colours: list[tuple[int, RGB]], background: RGB) -> RGB:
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


def ink_height(box: Any, background: RGB) -> int:
    """How tall the letters are, in pixels: the rows of the box that hold anything clearly
    different from the background. For one line of text that is close to its size."""
    chops = importlib.import_module("PIL.ImageChops")
    plain = importlib.import_module("PIL.Image").new("RGB", box.size, background)
    differs = chops.difference(box, plain).convert("L").point(lambda v: 255 if v > 48 else 0)
    bounds = differs.getbbox()
    return bounds[3] - bounds[1] if bounds else 0


def colours_of(box: Any) -> list[tuple[int, RGB]]:
    """The box's colours, most common first. Near-identical shades are counted together
    (32 levels a channel), and each group is given its true average colour, so a ratio
    worked out from it is not shifted by the grouping."""
    groups: dict[RGB, list[int]] = {}
    for count, (r, g, b) in box.getcolors(maxcolors=box.width * box.height) or []:
        group = groups.setdefault(_group((r, g, b)), [0, 0, 0, 0])
        group[0] += count
        group[1] += r * count
        group[2] += g * count
        group[3] += b * count
    merged = [(n, (round(r / n), round(g / n), round(b / n))) for n, r, g, b in groups.values()]
    return sorted(merged, key=lambda item: -item[0])


def hex_of(colour: RGB) -> str:
    """A colour as "#rrggbb"."""
    return "#{:02x}{:02x}{:02x}".format(*colour)
