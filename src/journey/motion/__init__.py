"""Motion and time: does a screen move by itself, or show messages that vanish?

- `watch(look, ...)`: look at a screen repeatedly for a few seconds without touching it,
  and report content that keeps moving with no way to pause it, and messages that came and
  went by themselves (code, no model)
- `from_wait(settled, waited)`: the coarse version, from what any walk already records

Input is a way to look at the screen (a function returning its elements) and a clock, so
it runs on any phone or on recorded screens.

- `MOTION`: all of it as a module (journey.module), with the probe a walk runs

Depends on: journey.screen and journey.module only.
"""

from journey.motion.module import MOTION
from journey.motion.watch import Finding, Motion, from_wait, watch

__all__ = ["MOTION", "Finding", "Motion", "from_wait", "watch"]
