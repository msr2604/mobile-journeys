"""Keys: can a journey be done with a keyboard or a switch, without touching the screen?

- `check(steps)`: for each step, can the control that was used take focus, and does the
  step need a gesture (a long press, a sideways swipe) that a key cannot make? (code)

- `out_of_reach(screen)`: the named controls on one screen that cannot take focus (code)

Input is a journey's steps as data (each screen's elements and the control used). No model.

- `KEYS`: all of it as a module (journey.module), for a walked journey or one screen

Depends on: journey.screen and journey.module only.
"""

from journey.keys.check import KeysResult, Step, StepResult, check, out_of_reach
from journey.keys.module import KEYS

__all__ = ["KEYS", "KeysResult", "Step", "StepResult", "check", "out_of_reach"]
