# colors

Does a screen work for people who see colour and contrast differently?

| Item | What |
|---|---|
| **Takes in** | one screenshot, the screen's elements when there are any, and the platform's profile (`module.Tools.platform`: its names for sheets, dialogs, drawers, web views; whether its fields draw an underline) |
| **Gives back** | the measured contrast of each text, each icon and each text field's edge, the screen as four kinds of colour vision see it, and what stops working |
| **Module** | `colours` (default), also on a dark-mode walk: `colours:dark` |
| **Uses a model** | to look at the picture; the contrast and the colour-vision views are code |
| **Depends on** | `screen.py`, `module.py`, `platform/`, the model interface; Pillow for the measuring |

## Use it alone

```bash
journey use colours --png shot.png --tree shot.json
journey build wikipedia --with colours,colours:dark
```

```python
import json
from journey.screen import screen_from_dict

screen = screen_from_dict(json.load(open("shots/0003.json")))   # a screen a walk saved
from pathlib import Path
from journey.colors import measure, measure_parts, simulate

png = Path("shots/0003.png").read_bytes()
for text in measure(png, screen.elements):
    if not text.passes:
        print(text.text, text.ratio, "needs", text.needed)   # WCAG contrast, from the pixels
for part in measure_parts(png, screen.elements):                # icons and text fields
    if not part.passes:
        print(part.kind, part.name, part.ratio, "needs", part.needed)
Path("red-weak.png").write_bytes(simulate(png, "protan") or b"")
```

## How it judges

1. **Code measures.** The contrast of every text against what is behind it, from the
   pixels, against the WCAG numbers (4.5 to 1; 3 to 1 for large text). And of every icon
   (a control with no words) against its background, and every text field's edge against
   the screen around it: 3 to 1. An icon below fails; a field with no visible edge is
   one to look at, since its hint may show where to type. A field's edge is its fill,
   its border, or the line under its text, found where it is drawn (a classic Android
   field draws it a few pixels above the bottom of its box); the field's own text is
   measured above that line. A part with something drawn over it is not measured. When
   a drawer, bottom sheet or dialog is open (known from the elements: a sheet's or a
   dialog's id, a DrawerLayout's open drawer, or a wordless clickable shade over the
   whole screen), the page beneath may be shaded with no element of its own, or may not
   be (a panel that draws no shade), and code cannot tell: what passes there is kept,
   and what would fail is handed on, never failed.
2. **Code renders** the screen for red-weak, green-weak, blue-weak and no-colour vision.
3. **The model looks** at the original next to those four and reports meaning carried by
   colour alone, states that look alike, what vanishes once its colour is gone, and faint
   text or faint parts (icons, outlines) the measurement cannot reach. It says whether a
   faint thing is text or a part; it does not pick the rule.
4. **Code sets the verdict** from the measurements and how serious the model said each
   finding is.
5. **Code files each finding under its WCAG 2.2 rule:**

   | Finding | Rule |
   |---|---|
   | measured text contrast, text over a picture, faint text the model saw | 1.4.3 Contrast (Minimum) |
   | measured icon or text-field edge, a faint icon, outline or state mark the model saw | 1.4.11 Non-text Contrast |
   | meaning by colour alone, states that look alike | 1.4.1 Use of Color |

   What vanishes once its colour is gone stays a finding, but it is kept off the
   scorecard: no A or AA rule asks for it (1.4.1 is about meaning told by colour alone).

   Reviews saved before the model told faint text from faint parts (`colours-2` and
   earlier) have one kind, `low_contrast`, for both. It stays under 1.4.11, as it was.

## Inside

`contrast.py` measuring text · `parts.py` measuring icons and fields · `pixels.py` the
arithmetic on pixels both share · `vision.py` the colour-vision views · `review.py` one
screenshot reviewed · `module.py` the module
