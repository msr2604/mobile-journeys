"""Looking only once the screen has stopped changing.

A page that is still loading, or a tip that slides in a moment after the page opened, makes
the model decide about a screen that is already gone: the move is then held back by the
executor's re-check and the whole decision is wasted. So a look is confirmed by a quick
glance a moment later, and taken again while the two differ. A screen that never comes to
rest (a video, a spinner) is used as it is once the time or the number of tries runs out.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

from journey.device.port import Device, Observation

INTERVAL = 0.3               # seconds between a look and the glance that confirms it


@dataclass(frozen=True, slots=True)
class Look:
    obs: Observation
    relooks: int = 0         # how many times the screen had changed and was read again
    settled: bool = True     # False: time ran out while it was still changing


def settled_look(device: Device, sleep: Callable[[float], None], limit: float,
                 interval: float = INTERVAL,
                 now: Callable[[], float] = time.monotonic) -> Look:
    """One full look at a screen that holds still, waiting at most `limit` seconds.
    `limit` 0 turns the waiting off."""
    obs = device.observe()
    if limit <= 0:
        return Look(obs)
    deadline = now() + limit
    tries = max(1, round(limit / interval))          # a bound that needs no clock
    relooks = 0
    for _ in range(tries):
        sleep(interval)
        if _layout(device.observe(screenshot=False)) == _layout(obs):
            return Look(obs, relooks)
        if now() >= deadline:
            break
        obs = device.observe()
        relooks += 1
    return Look(obs, relooks, settled=False)


def _layout(obs: Observation) -> tuple[object, ...]:
    """What is where. Stricter than `uitree.signature`: a list that is still scrolling has
    the same elements in other places, and a tap aimed at it would miss."""
    return (obs.foreground, obs.keyboard,
            tuple((e.cls, e.resource_id, e.label, e.bounds, e.checked, e.enabled)
                  for e in obs.elements))
