# screenreader

Could a blind person use this screen, or do this journey? This part works out what a
screen reader would say and judges a journey by ear.

| | |
|---|---|
| **Takes in** | a screen's elements, or a walked journey (each step's screen and the control it used) |
| **Gives back** | what is read out, what is wrong with it, and whether each step can be found by ear |
| **Modules** | `reader` (the default: a saved walk replayed by ear) and `by-ear` (opt-in: the agent walks with no picture) |
| **Uses a model** | to pick by ear; what is read out and the audit are code |
| **Depends on** | `screen.py`, `module.py`, the model interface |

## Use it alone

```bash
journey use reader --png shot.png --tree shot.json --want "my open tabs"
journey build wikipedia --with reader
```

```python
import json
from journey.screen import screen_from_dict

screen = screen_from_dict(json.load(open("shots/0003.json")))   # a screen a walk saved
from journey.screenreader import announce, audit

for stop in announce(screen.elements):
    print(stop.text)                       # "Search, button", "7, button", ...
for finding in audit(screen).findings:
    print(finding.kind, finding.detail)    # unlabeled, vague_label, small_target, tight_target, order_jump
```

## How it judges

```mermaid
sequenceDiagram
    participant C as Code
    participant M as Model
    C->>C: build what a screen reader says on this screen
    C->>M: only that text, and where the step should lead
    M-->>C: the item it would pick
    C->>C: is that the control the walk really used?
```

The model never sees the screen. Code compares its pick with what the walk did, so a
control with no name, or a name that points the wrong way, shows up as a step that cannot
be found.

## Inside

`announce.py` what is read out · `audit.py` what is wrong on one screen · `order.py`
reading order · `walk.py` a journey replayed by ear · `view.py` the agent's by-ear view ·
`module.py` both modules
