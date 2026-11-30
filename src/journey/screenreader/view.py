"""A walk by ear: the agent is given only what a screen reader would say.

`ByEar` is a way of perceiving a screen that a live walk can be given in place of sight
(it has the shape the explorer asks for: `rules`, `points`, `describe`). The agent gets no
picture and no layout, only the screen reader's stops in order, each with its number. It is
told to act only on those, and the walk refuses any touch at a point that is not an item
of the screen. If it still completes the journey, a screen-reader user plausibly can; where it gets
stuck is where they would.

It is stricter than replaying a sighted walk (journey.screenreader.walk): here the agent
has to find its own way with nothing but names.
"""

from journey.platform import ANDROID, PlatformProfile
from journey.screen import Observation
from journey.screenreader.announce import announce

MAX_STOPS = 120

RULES = """\
- In this walk you are blind and use a screen reader. You get no picture of the screen. \
You get what the screen reader says for each item, in the order it moves through them: the \
item's name, what kind of thing it is, and its state. That is all you know.
- Act only on listed items, by their number. Never give x and y: you cannot see where \
anything is.
- An item read as "unlabeled" says nothing about what it does. Do not use it unless \
nothing else can work; if you do, say in your note that you had to guess.
- Name each screen from what you hear. If what you hear is not enough to go on, end the \
journey as "blocked" and say what was missing: that is a finding, not a failure of yours.
"""


class ByEar:
    """Perceive the screen as a screen-reader user does, on `platform` (Android unless
    told)."""

    rules = RULES
    points = False

    def __init__(self, platform: PlatformProfile = ANDROID) -> None:
        self.platform = platform

    def describe(self, obs: Observation) -> tuple[str, tuple[bytes, ...]]:
        stops = announce(obs.elements, self.platform)
        lines = [f"[{s.index}] {s.text}" for s in stops[:MAX_STOPS]]
        more = (f"\n(+{len(stops) - MAX_STOPS} more items further on; scroll to reach them)"
                if len(stops) > MAX_STOPS else "")
        can_scroll = any(e.scrollable for e in obs.elements)
        head = (f"== This screen, as the screen reader reads it ==\nIn front: "
                f"{obs.foreground or 'unknown'}. Keyboard: "
                f"{'shown' if obs.keyboard else 'hidden'}."
                + (" The screen can be scrolled for more." if can_scroll else ""))
        if not lines:
            return head + "\nThe screen reader finds nothing to read on this screen.", ()
        return head + "\nItems in order (number, then what is read out):\n" \
            + "\n".join(lines) + more, ()
