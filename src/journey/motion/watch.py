"""Does a screen move by itself, or show messages that vanish?

Two things that shut people out, both about time (WCAG 2.2: 2.2.2 Pause, Stop, Hide;
2.2.1 Timing Adjustable):

- Content that keeps moving by itself (a carousel that advances, a ticker, an animation)
  for more than five seconds, with no way to pause it. It pulls attention away, and for a
  screen-reader or a magnifier user the thing they were reading is gone.
- A message that disappears on its own after a few seconds ("Saved. Undo"). A person who
  reads slowly, uses a screen reader or a switch may not reach it before it is gone.

`watch` looks at a screen again and again for a few seconds without touching it, and
reports what changed with nobody doing anything. How long something moved is read off
the clock, from its first change to its last, so it does not depend on how long a look
takes. A screen whose changes keep coming is watched longer, until that can be said: a
carousel that turns every three seconds shows two changes in eight seconds, which could
as well be a page that updated twice.

It is code, with no model: it is given a way to look (a function that returns the screen's
elements) and a clock, so it works with any phone, or with recorded screens in a test.
"""

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from itertools import pairwise
from typing import Any

from journey.screen import Element, Observation

WATCH_SECONDS = 8.0
MAX_WATCH = 20.0             # a screen whose changes keep coming is watched this long at most
INTERVAL = 0.5
MOVING_LIMIT = 5.0           # seconds: moving for longer than this needs a way to pause
GAP = 5.0                    # changes further apart than this are separate updates
MIN_CHANGES = 3              # fewer changes than this are updates, not something moving
# A control that stops what moves says so: its whole name is one of these, or it begins
# "Pause ..." or "Stop ...", or it closes one named thing ("Close ad", "Skip intro") that
# is not a part of the app's own frame. "Close search", "Playlists" and "Skip to content"
# stop nothing.
PAUSE_NAMES = ("pause", "stop", "play", "mute", "skip", "close", "dismiss", "play/pause",
               "pause/play")
PAUSE_STARTS = ("pause ", "stop ")
CLOSES = ("close", "dismiss", "skip")
NOT_CONTENT = ("search", "menu", "drawer", "navigation", "tab", "tabs", "keyboard",
               "dialog", "settings")
PASSING = ("loading", "please wait", "refreshing", "updating", "syncing", "searching",
           "connecting")
MAX_MESSAGES = 5


@dataclass(frozen=True, slots=True)
class Finding:
    kind: str                # moves, vanishing_message
    detail: str
    seconds: float           # how long it moved, or how long the message stayed

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Motion:
    watched: float                       # seconds the screen was watched
    changes: int                         # looks at which it differed from the look before
    moving_for: float                    # the longest stretch of changes that kept
    #                                      coming, from its first to its last, in seconds
    still_moving: bool                   # it changed in the last second of the watch
    can_pause: bool                      # a control named pause, stop or close is there
    came_and_went: list[tuple[str, float]] = field(default_factory=list)   # (words, seconds)

    @property
    def findings(self) -> list[Finding]:
        out = []
        if self.moving_for > MOVING_LIMIT and not self.can_pause:
            more = " and was still moving at the end" if self.still_moving else ""
            out.append(Finding("moves", f"the screen kept changing by itself for "
                               f"{self.moving_for:.0f} seconds{more}, and nothing on it is "
                               "named pause or stop", round(self.moving_for, 1)))
        rotating = self.moving_for > MOVING_LIMIT    # then what came and went is the motion
        for words, seconds in [] if rotating else self.came_and_went[:MAX_MESSAGES]:
            out.append(Finding("vanishing_message", f"\"{words}\" appeared and was gone "
                               f"after about {seconds:.0f} seconds, with nobody dismissing "
                               "it", round(seconds, 1)))
        return out

    def to_dict(self) -> dict[str, Any]:
        return {"watched": round(self.watched, 1), "changes": self.changes,
                "moving_for": round(self.moving_for, 1), "still_moving": self.still_moving,
                "can_pause": self.can_pause,
                "came_and_went": [[w, round(s, 1)] for w, s in self.came_and_went],
                "findings": [f.to_dict() for f in self.findings]}


def watch(look: Callable[[], Observation], sleep: Callable[[float], None] = time.sleep,
          now: Callable[[], float] = time.monotonic, seconds: float = WATCH_SECONDS,
          interval: float = INTERVAL, longest: float = MAX_WATCH) -> Motion:
    """Watch a screen for `seconds` without touching it, and for up to `longest` while its
    changes keep coming and it cannot yet be said whether it is moving. `look` returns the
    screen as it is now (its elements are enough; no picture is needed)."""
    start = now()
    before = look()
    changed: list[float] = []                    # when each change was seen, by the clock
    born = dict.fromkeys(_words(before), 0.0)    # when each piece of text was first seen
    gone: list[tuple[str, float]] = []
    limit = max(seconds, longest)
    for _ in range(max(1, round(limit / interval))):     # a bound that needs no clock
        sleep(interval)
        obs = look()
        at = now() - start
        if _layout(obs) != _layout(before):
            changed.append(at)
            old, new = _words(before), _words(obs)
            for words in new - old:
                born.setdefault(words, at)
            for words in old - new:              # it left with nobody touching the screen
                lived = at - born.pop(words, 0.0)
                if not _replaced(words, before, obs) and not _passing(words):
                    gone.append((words, lived))
        before = obs
        if at >= limit or (at >= seconds and not _undecided(changed, at)):
            break
    watched = now() - start
    moving = max(_runs(changed), key=_span, default=[])
    return Motion(watched=watched, changes=len(changed), moving_for=_span(moving),
                  still_moving=bool(changed) and watched - changed[-1] <= max(
                      [2 * interval, *(b - a for a, b in pairwise(moving))]),
                  can_pause=_can_pause(before), came_and_went=gone)


def _runs(changed: list[float]) -> list[list[float]]:
    """The changes, split where more than `GAP` seconds passed with none: each part is one
    stretch of something moving, or one update."""
    runs: list[list[float]] = []
    for at in changed:
        if runs and at - runs[-1][-1] <= GAP:
            runs[-1].append(at)
        else:
            runs.append([at])
    return runs


def _span(run: list[float]) -> float:
    """How long a stretch of changes lasted. Moving means changing again and again: two
    changes are a screen that updated twice, however far apart."""
    return run[-1] - run[0] if len(run) >= MIN_CHANGES else 0.0


def _undecided(changed: list[float], at: float) -> bool:
    """Changes are still coming, and it cannot be said yet that the screen has been moving
    for longer than the limit: worth watching on."""
    runs = _runs(changed)
    return bool(runs) and at - runs[-1][-1] <= GAP and _span(runs[-1]) <= MOVING_LIMIT


def _layout(obs: Observation) -> tuple[object, ...]:
    return (obs.foreground, tuple((e.cls, e.resource_id, e.label, e.bounds) for e in obs.elements))


def _words(obs: Observation) -> set[str]:
    return {" ".join(e.label.split())[:80] for e in obs.elements if e.label.strip()}


def _replaced(words: str, before: Observation, after: Observation) -> bool:
    """Other text now stands where these words stood: "Loading..." gave way to the page,
    "12:01" became "12:02". That is the screen updating, not a message going away."""
    was = next((e for e in before.elements if " ".join(e.label.split())[:80] == words), None)
    if was is None or was.area <= 0:
        return False
    x1, y1, x2, y2 = was.bounds
    for e in after.elements:
        if not e.label.strip() or e.area <= 0:
            continue
        w = min(x2, e.bounds[2]) - max(x1, e.bounds[0])
        h = min(y2, e.bounds[3]) - max(y1, e.bounds[1])
        if w > 0 and h > 0 and w * h >= 0.3 * was.area:
            return True
    return False


def _passing(words: str) -> bool:
    """Words that are there only while something loads. Their going is the point of them."""
    return any(word in words.lower() for word in PASSING)


def _can_pause(obs: Observation) -> bool:
    return any(_names_pause(e) for e in obs.elements if e.actionable)


def _names_pause(e: Element) -> bool:
    name = " ".join(e.label.lower().strip(" .!").split())
    words = name.split()
    closes_one_thing = len(words) == 2 and words[0] in CLOSES and words[1] not in NOT_CONTENT
    return name in PAUSE_NAMES or name.startswith(PAUSE_STARTS) or closes_one_thing
