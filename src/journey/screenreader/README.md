# screenreader

Could a blind person use this screen, or do this journey? This part works out what a
screen reader would say and judges a journey by ear.

| | |
|---|---|
| **Takes in** | a screen's elements, or a walked journey (each step's screen and the control it used), and the platform's profile (`module.Tools.platform`: its widget classes, its toolkits' habits, its touch target) |
| **Gives back** | what is read out, what is wrong with it, and whether each step can be found by ear |
| **Modules** | `reader` (the default: a saved walk replayed by ear) and `by-ear` (opt-in: the agent walks with no picture) |
| **Uses a model** | to pick by ear; what is read out and the audit are code |
| **Depends on** | `screen.py`, `module.py`, `platform/`, the model interface |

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

Sizes are in points (dp on Android), from the density the phone reported with the
screen. A screen saved without it is measured as a typical phone of its platform (412 dp
across on Android, 390 points on iOS; [platform](../platform/README.md)), and a size
finding measured that way says "about" and "a guess". A 48 dp Android button is not
tight; under 48 dp on Android or 44 points on iOS is.

The model never sees the screen. Code compares its pick with what the walk did, so a
control with no name, or a name that points the wrong way, shows up as a step that cannot
be found.

In the `by-ear` walk the agent hears a screen in parts of at most 120 items (to keep each
move cheap). It asks for the next part by answering "wait" with the text "more" (or "from
N" for item N, "start" for the top), as a person swipes on; nothing on the phone is
pressed, and any item of the screen can be used, whichever part was heard last. So a
panel read after hundreds of map markers can still be reached. How the walk ended is
still judged by code and the second look.

## How close it is to TalkBack

Measured on 20 native screens of Wikipedia for Android (TalkBack 17, API 37 emulator,
November 2026): TalkBack stepped through each screen with real swipes and its speech was
logged; the simulation read the same screen's tree. Of TalkBack's 250 stops the
simulation has 249, 97% under the same name, in the same order, with no stop TalkBack
does not make (before the fixes below: 240 found, 89% named alike, 11 extra stops). The
screens and TalkBack's words are in `tests/data/talkback`, and a test holds the
simulation to them.

What it follows, as TalkBack does: text inside a control is read with it, never as a stop
of its own, even when the control has a name of its own; a part that takes focus inside a
row (a focusable box) is its own stop and not in the row's name; a scroll view or list is
not a stop; a card wrapped in an outer box of the same size is one stop. A small control
floating over a map or a list is not counted as an order jump.

What it does not model: web content (TalkBack hands it to the browser engine; it could not
be stepped on this emulator), the keyboard and other windows, headings, roles beyond the
class name ("Tab", "Check box", "Page", "1 of 5"), the "Double-tap to activate" hints, the
order an app sets with `accessibilityTraversalBefore`, and views marked
`importantForAccessibility="no"` (the uncompressed dump does not say so; on these screens
no stop came from one).

## Inside

`announce.py` what is read out · `audit.py` what is wrong on one screen · `order.py`
reading order · `walk.py` a journey replayed by ear · `view.py` the agent's by-ear view ·
`module.py` both modules
