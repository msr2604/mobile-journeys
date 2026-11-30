"""Is the app back as it was when the walk began?

Clearing an app's data takes more than its settings away. An app that showed a full map
or list at the start of the walk may open on an empty one after a clear (the map over
another part of the world, a list with nothing in it), and every journey after would
start from there. So the walk keeps the app's first screen, once it was ready, and after
each reset compares the screen in front with it, by code and coarsely:

- another screen: the frame differs (`PlatformProfile.same_frame`)
- emptier: a kind of item the first screen had many of (by its class and id, and by its
  name too) is down to less than half

Only "clearly different" counts. Numbers that drift (a live map's buses) stay within
half; more items than before is never a difference.
"""

from collections import Counter

from journey.platform import PlatformProfile
from journey.screen import Element, Observation

FULL = 5                         # this many items of one kind make a full list or map
EMPTIER = 0.5                    # ...and fewer than this share of them now is emptier


def _groups(elements: tuple[Element, ...]) -> Counter[tuple[str, ...]]:
    """How many items of each kind are shown: by class and id, and by class, id and name."""
    counts: Counter[tuple[str, ...]] = Counter()
    for e in elements:
        if e.area <= 0:
            continue
        counts[(e.kind, e.resource_id)] += 1
        if e.label.strip():
            counts[(e.kind, e.resource_id, " ".join(e.label.split())[:40])] += 1
    return counts


def differs(start: Observation, now: Observation, platform: PlatformProfile) -> str:
    """How the screen `now` differs clearly from the walk's first screen `start`, in
    words; "" when it does not."""
    if not platform.same_frame(start.elements, now.elements):
        return "the app opens on another screen than at the start of the walk"
    was, is_now = _groups(start.elements), _groups(now.elements)
    emptier = [(n, is_now[key], key) for key, n in was.items()
               if n >= FULL and is_now[key] < n * EMPTIER]
    if not emptier:
        return ""
    n, m, key = max(emptier, key=lambda found: (len(found[2]), found[0] - found[1]))
    name = f" \"{key[2]}\"" if len(key) > 2 else ""
    return (f"the first screen is emptier than at the start of the walk: {n} "
            f"{key[0]}{name} items then, {m} now")
