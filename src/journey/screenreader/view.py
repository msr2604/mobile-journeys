"""A walk by ear: the agent is given only what a screen reader would say.

`ByEar` is a way of perceiving a screen that a live walk can be given in place of sight
(it has the shape the explorer asks for: `rules`, `points`, `describe`). The agent gets no
picture and no layout, only the screen reader's stops in order, each with its number. It is
told to act only on those, and the walk refuses any touch at a point that is not an item
of the screen. If it still completes the journey, a screen-reader user plausibly can; where it gets
stuck is where they would.

It is stricter than replaying a sighted walk (journey.screenreader.walk): here the agent
has to find its own way with nothing but names.

A screen can have hundreds of stops (a map's markers before the panel a person wants).
One description holds `MAX_STOPS` of them, to keep each move's cost down; the agent asks
for the next ones as a screen-reader user swipes on, by answering "wait" with the text
"more" (or "from N", to start at item N). That touches nothing on the phone; the next
description starts there, on the same screen (after any other move, reading starts at
the top again). Every item can be reached this way, and any
item of the screen can be used, whichever part was read last.
"""

import re

from journey.platform import ANDROID, PlatformProfile
from journey.screen import Observation
from journey.screenreader.announce import announce

MAX_STOPS = 120
MORE, FROM, TOP = "more", re.compile(r"from\s+\[?(\d+)"), "start"

RULES = """\
- In this walk you are blind and use a screen reader. You get no picture of the screen. \
You get what the screen reader says for each item, in the order it moves through them: the \
item's name, what kind of thing it is, and its state. That is all you know.
- Act only on listed items, by their number. Never give x and y: you cannot see where \
anything is.
- An item read as "unlabeled" says nothing about what it does. Do not use it unless \
nothing else can work; if you do, say in your note that you had to guess.
- A long screen is read in parts of at most 120 items. To hear the next part, answer \
action "wait" with text "more"; "from N" starts at item N, "start" at the top. That moves \
nothing on the screen, as a swipe to the next item does not; "scroll" moves the screen \
itself. Any item of the screen can be used, whichever part you heard last.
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
        self._frame = ""                 # the screen the reading is on
        self._first = 0                  # where its next description starts, in reading order
        self._asked = False              # ...as the agent asked since the last description
        self._read: tuple[int, ...] = ()     # the item numbers of that screen, in order

    def read_on(self, ask: str) -> str:
        """The next part of the screen read last, as the agent asked for it ("" when
        `ask` is not such a request)."""
        words = ask.strip().lower()
        found = FROM.search(words)
        total = len(self._read)
        if found:
            number = int(found.group(1))
            first = next((at for at, index in enumerate(self._read) if index >= number), total)
        elif words.startswith(MORE):
            first = self._first + MAX_STOPS
        elif words.startswith(TOP):
            first = 0
        else:
            return ""
        if first >= total:
            return (f"read on: there are no more items on this screen ({total} in all); "
                    "nothing was pressed")
        self._first, self._asked = first, True
        return (f"read on: items {first + 1} to {min(first + MAX_STOPS, total)} of {total} "
                "of this screen are read next; nothing was pressed")

    def describe(self, obs: Observation) -> tuple[str, tuple[bytes, ...]]:
        stops = announce(obs.elements, self.platform)
        frame = self.platform.frame_of(obs.elements)
        if frame != self._frame or not self._asked:   # read from the top, as after a move
            self._frame, self._first = frame, 0
        self._asked = False
        self._read = tuple(s.index for s in stops)
        first = self._first if self._first < len(stops) else 0
        shown = stops[first:first + MAX_STOPS]
        lines = [f"[{s.index}] {s.text}" for s in shown]
        after = len(stops) - first - len(shown)
        part = (f"\n(Items {first + 1} to {first + len(shown)} of {len(stops)}, in reading "
                "order." + (f" {after} more after these: answer \"wait\" with text "
                            "\"more\" to hear them." if after else "")
                + (" Earlier ones: \"start\"." if first else "") + ")"
                if len(stops) > MAX_STOPS else "")
        can_scroll = any(e.scrollable for e in obs.elements)
        head = (f"== This screen, as the screen reader reads it ==\nIn front: "
                f"{obs.foreground or 'unknown'}. Keyboard: "
                f"{'shown' if obs.keyboard else 'hidden'}."
                + (" The screen can be scrolled for more." if can_scroll else ""))
        if not lines:
            return head + "\nThe screen reader finds nothing to read on this screen.", ()
        return head + "\nItems in order (number, then what is read out):\n" \
            + "\n".join(lines) + part, ()
