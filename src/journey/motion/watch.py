"""Does a screen move by itself, or show messages that vanish?

Two things that shut people out, both about time (WCAG 2.2: 2.2.2 Pause, Stop, Hide;
2.2.1 Timing Adjustable; 4.1.3 Status Messages):

- Content that keeps moving by itself (a carousel that advances, a ticker, an animation)
  for more than five seconds, with no way to pause it. It pulls attention away, and for a
  screen-reader or a magnifier user the thing they were reading is gone.
- A message that disappears on its own after a few seconds ("Saved. Undo"). A person who
  reads slowly, uses a screen reader or a switch may not reach it before it is gone.

`watch` looks at a screen again and again for a few seconds without touching it, and
reports what changed with nobody doing anything. It is code, with no model: it is given a
way to look (a function that returns the screen's elements) and a clock, so it works with
any phone, or with recorded screens in a test.
"""

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from journey.screen import Element, Observation

WATCH_SECONDS = 8.0
INTERVAL = 0.5
MOVING_LIMIT = 5.0           # seconds: moving for longer than this needs a way to pause
PAUSE_WORDS = ("pause", "stop", "play", "mute", "skip", "close", "dismiss")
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
    moving_for: float                    # from the first change to the last, in seconds
    still_moving: bool                   # it changed in the last second of the watch
    can_pause: bool                      # a control named pause, stop, close... is there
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
          interval: float = INTERVAL) -> Motion:
    """Watch a screen for `seconds` without touching it. `look` returns the screen as it
    is now (its elements are enough; no picture is needed)."""
    start = now()
    before = look()
    last_change = -1.0
    changes = 0
    streak = longest = 0.0                       # seconds of change with no still look between
    born = dict.fromkeys(_words(before), 0.0)    # when each piece of text was first seen
    gone: list[tuple[str, float]] = []
    tries = max(1, round(seconds / interval))    # a bound that needs no clock
    for _ in range(tries):
        sleep(interval)
        obs = look()
        at = now() - start
        if _layout(obs) != _layout(before):
            changes += 1
            streak += interval
            longest = max(longest, streak)
            last_change = at
            old, new = _words(before), _words(obs)
            for words in new - old:
                born.setdefault(words, at)
            for words in old - new:              # it left with nobody touching the screen
                lived = at - born.pop(words, 0.0)
                if not _replaced(words, before, obs) and not _passing(words):
                    gone.append((words, lived))
        else:
            streak = 0.0                         # it stood still: the motion had an end
        before = obs
        if at >= seconds:
            break
    watched = now() - start
    # moving means changing look after look: two separate changes six seconds apart are
    # a screen that updated twice, not one that moved for six seconds
    return Motion(watched=watched, changes=changes, moving_for=longest if changes > 1 else 0.0,
                  still_moving=changes > 0 and watched - last_change <= 2 * interval,
                  can_pause=_can_pause(before), came_and_went=gone)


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
    label = e.label.lower()
    return any(word in label.split() or label.startswith(word) for word in PAUSE_WORDS)
