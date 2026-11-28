"""Does the screen reader move through a screen in the order it is laid out?

A sighted person reads a screen top to bottom, and each row from its start. A screen
reader moves in the order the app lists its items. When the two differ, a blind person
hears the screen out of order: the content before its title, a dialog's buttons before its
question, the bottom bar in the middle of a form (WCAG 2.2: 1.3.2 Meaningful Sequence and
2.4.3 Focus Order).

This is code: it reports each place where the reader's next stop lies wholly above the
one it just read, and either straight above it or more than a row away. Going sideways
inside a row is not judged (so languages written either way give the same result), and
neither is stepping from the foot of one column to the head of the next, which is how two
columns side by side are properly read.
"""

from itertools import pairwise

from journey.screen import Element
from journey.screenreader.announce import Announcement

MAX_JUMPS = 5


def jumps(stops: list[Announcement], elements: tuple[Element, ...] | list[Element]
          ) -> list[tuple[Announcement, Announcement]]:
    """Each pair (from, to) where the screen reader has gone back up the screen."""
    box = {e.index: e.bounds for e in elements}
    found = []
    for at, (before, after) in enumerate(pairwise(stops)):
        left, top, right, bottom = box[before.index]
        after_left, _, after_right, after_bottom = box[after.index]
        if after_bottom > top:
            continue                             # not above: reading goes on downwards
        straight_up = min(right, after_right) > max(left, after_left)
        far = top - after_bottom > bottom - top  # more than this item's own height away
        if straight_up or (far and not _next_column(stops, at, box)):
            found.append((before, after))
    return found[:MAX_JUMPS]


def _next_column(stops: list[Announcement], at: int,
                 box: dict[int, tuple[int, int, int, int]]) -> bool:
    """The step from `stops[at]` up to `stops[at + 1]` goes from the foot of one column to
    the head of the one beside it: the reader was coming down a column before it, and goes
    on down another after it. However tall the columns are, that is in order."""
    def below(upper: int, lower: int) -> bool:
        a, b = box[stops[upper].index], box[stops[lower].index]
        return b[1] >= a[1] and min(a[2], b[2]) > max(a[0], b[0])     # lower, and in line

    came_down = at >= 1 and below(at - 1, at)
    goes_down = at + 2 < len(stops) and below(at + 1, at + 2)
    return came_down and goes_down
