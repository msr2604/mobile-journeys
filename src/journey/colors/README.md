# colors

Does a screen work for people who see colour and contrast differently?

| | |
|---|---|
| **Takes in** | one screenshot, and the screen's elements when there are any |
| **Gives back** | each text's measured contrast, the screen as four kinds of colour vision see it, and what stops working |
| **Module** | `colours` (default), also on a dark-mode walk: `colours:dark` |
| **Uses a model** | to look at the picture; the contrast and the colour-vision views are code |
| **Depends on** | `screen.py`, `module.py`, the model interface; Pillow for the measuring |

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
from journey.colors import measure, simulate

png = Path("shots/0003.png").read_bytes()
for text in measure(png, screen.elements):
    if not text.passes:
        print(text.text, text.ratio, "needs", text.needed)   # WCAG contrast, from the pixels
Path("red-weak.png").write_bytes(simulate(png, "protan") or b"")
```

## How it judges

1. **Code measures.** The contrast of every text against what is behind it, from the
   pixels, against the WCAG numbers (4.5 to 1; 3 to 1 for large text).
2. **Code renders** the screen for red-weak, green-weak, blue-weak and no-colour vision.
3. **The model looks** at the original next to those four and reports meaning carried by
   colour alone, states that look alike, and faint icons the measurement cannot reach.
4. **Code sets the verdict** from the measurements and how serious the model said each
   finding is.

## Inside

`contrast.py` measuring · `vision.py` the colour-vision views · `review.py` one
screenshot reviewed · `module.py` the module
