# keys

Can a journey be done without touching the screen, with a keyboard?

| Item | What |
|---|---|
| **Takes in** | a walked journey's steps (each screen's elements and the control used), or one screen |
| **Gives back** | controls that do not say they can take focus, and steps that need a gesture only a finger can make (a long press or a sideways swipe on something that does not say it takes one) |
| **Module** | `keys` (default) |
| **Uses a model** | no: code only |
| **Depends on** | `screen.py`, `module.py` |

## Use it alone

```bash
journey use keys --png shot.png --tree shot.json
journey build wikipedia --with keys
```

```python
import json
from journey.keys import out_of_reach
from journey.screen import screen_from_dict

screen = screen_from_dict(json.load(open("shots/0003.json")))
print(out_of_reach(screen))        # named controls that do not say they can take focus
```

It reads what each screen says about itself. It does not press keys on a phone: stepping
through a screen with Tab moves the page, which a walk that has to go on cannot afford. So
focus order, whether focus can be seen, and focus traps are not looked at. On Flutter
"can take focus" is about the screen reader's focus, so a clean result there says little
about a keyboard. Android's Switch Access works through the screen reader's actions, not
key focus: this says nothing about it.

## Inside

`check.py` the check · `module.py` the module
