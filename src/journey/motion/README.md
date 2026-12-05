# motion

Does a screen move by itself, or show messages that vanish before they can be read?

| Item | What |
|---|---|
| **Takes in** | a way to look at a screen (a function that returns its elements) and a clock |
| **Gives back** | content that keeps moving with no way to pause it, and messages that came and went |
| **Module** | `motion`: each new screen of the second pass is watched, untouched, before the next move |
| **Uses a model** | no: code only |
| **Depends on** | `screen.py`, `module.py` |

## Use it alone

```bash
journey build wikipedia --with motion      # walks, watching each new screen for 8 seconds
```

```python
from journey.motion import watch

motion = watch(look)        # look() returns the screen as it is now; nothing is touched
for finding in motion.findings:
    print(finding.kind, finding.detail)    # moves, vanishing_message
```

`look` can come from a phone or from recorded screens, and the clock and the sleep can be
passed in, which is how the tests run it in no time. A single screenshot says nothing
about movement, so this module judges walks only.

## Inside

`watch.py` watching one screen · `module.py` the module and the probe a walk runs
