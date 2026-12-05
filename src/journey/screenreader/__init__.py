"""Screen reader (simulated): what a screen reader user would hear, and can they do the journey?

Four things, each usable on its own:

- `announce(elements)`: what a screen reader says on a screen, stop by stop (code)
- `audit(screen)`: controls with no name, vague or repeated names, small targets, and
  places where the reading order goes back up the screen (code)
- `walk(llm, name, goal, steps)`: a journey walked by ear: at each step a model hears only
  what the screen reader says and picks; code compares its pick with the control that was
  really used. `find(llm, screen, want)` is the same test for one screen.
- `ByEar`: a way of perceiving for a live walk: the agent gets only what is read out

Input is a screen as data (journey.screen), never a phone: this part reads what was saved,
so it runs after a walk, on one journey or on one screen from anywhere.

- `READER`, `BY_EAR`: the replay and the walk by ear as modules (journey.module)

Depends on: journey.screen, journey.platform (the platform profiles), journey.llm (the
model interface) and journey.module only.
"""

from journey.screenreader.announce import Announcement, announce, stop_for
from journey.screenreader.audit import Finding, ScreenAudit, audit
from journey.screenreader.module import BY_EAR, READER
from journey.screenreader.order import jumps
from journey.screenreader.view import ByEar
from journey.screenreader.walk import JourneyWalk, Pick, StepResult, StepView, find, walk

__all__ = [
           "BY_EAR",
           "READER",
           "Announcement",
           "ByEar",
           "Finding",
           "JourneyWalk",
           "Pick",
           "ScreenAudit",
           "StepResult",
           "StepView",
           "announce",
           "audit",
           "find",
           "jumps",
           "stop_for",
           "walk",
]
