# layout

Does a screen still work with the text at its largest size?

| Item | What |
|---|---|
| **Takes in** | one screenshot taken with large text, and the screen's elements when there are any |
| **Gives back** | text cut off, clipped or overlapping, controls out of reach, text that did not grow; and, from code alone, a control the journey used that is no longer on the screen |
| **Module** | `layout`, on a walk made with text at 200% (`large-text`) |
| **Uses a model** | to look at the picture; what runs past the screen's edge is code |
| **Depends on** | `screen.py`, `module.py`, the model interface |

## Use it alone

```bash
journey use layout --png large-text-shot.png --tree shot.json
journey build wikipedia --with layout          # walks with the largest text, then judges
```

```python
import json
from journey.layout import fit
from journey.screen import screen_from_dict

screen = screen_from_dict(json.load(open("shots/0003.json")))
for problem in fit(screen):
    print(problem.kind, problem.detail, "certain" if problem.certain else "look here")
```

Something else sets the phone's text size and takes the picture; this part only judges
it. In journey that is the builder, which puts the phone back afterwards.

## Inside

`fit.py` what the elements alone show · `review.py` one screenshot reviewed · `module.py`
the module
