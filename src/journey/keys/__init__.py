"""Keys: can a journey be done with a keyboard or a switch, without touching the screen?

- `check(steps)`: for each step, can the control that was used take focus, and does the
  step need a gesture (a long press, a sideways swipe) that a key cannot make? (code)

Input is a journey's steps as data (each screen's elements and the control used). No model.

Depends on: journey.screen only.
"""

from journey.keys.check import KeysResult, Step, StepResult, check

__all__ = ["KeysResult", "Step", "StepResult", "check"]
