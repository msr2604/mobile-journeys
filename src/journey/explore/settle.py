"""Looking only once the screen has stopped changing.

A page that is still loading, or a tip that slides in a moment after the page opened, makes
the model decide about a screen that is already gone: the move is then held back by the
executor's re-check and the whole decision is wasted. So the screen is watched with quick
glances (the elements only, a few hundredths of a second each) until two in a row agree,
and only then is the full look with its screenshot taken, once. Taking a screenshot on
every try made a changing screen cost seconds; glances make it cost a fraction of that. A
screen that never comes to rest (a video, a spinner) is used as it is once the time or the
number of tries runs out.

"Agree" means the two glances show the same screen (`alike.alike`): the same elements and
labels at about the same places. A screen that is alive (a vehicle moving on a map, a
countdown ticking) agrees with itself when only its numbers tick or the moving stays in a
small area; it is at rest for every purpose a move has. Such a look says so (`restless`).

Each full look is timed (`Look.reads`): on a busy machine the phone can take seconds to read
its screen, and that is where a slow run's time goes. Timing it changes nothing it does.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

from journey.device.port import Device
from journey.explore.alike import alike
from journey.screen import Observation

INTERVAL = 0.3               # seconds between a look and the glance that confirms it


@dataclass(frozen=True, slots=True)
class Look:
    obs: Observation
    relooks: int = 0         # how many times the screen had changed and was read again
    settled: bool = True     # False: time ran out while it was still changing
    reads: tuple[float, ...] = ()    # seconds each full look (elements + screenshot) took
    restless: bool = False   # it was seen changing by itself in a way that is let pass


def settled_look(device: Device, sleep: Callable[[float], None], limit: float,
                 interval: float = INTERVAL,
                 now: Callable[[], float] = time.monotonic,
                 timer: Callable[[], float] = time.perf_counter) -> Look:
    """One full look at a screen that holds still, waiting at most `limit` seconds.
    `limit` 0 turns the waiting off. `timer` times each full look, apart from `now`, the
    clock of the wait."""
    reads: list[float] = []

    def read() -> Observation:
        began = timer()
        obs = device.observe()
        reads.append(round(timer() - began, 2))
        return obs

    if limit <= 0:
        return Look(read(), reads=tuple(reads))
    deadline = now() + limit
    tries = max(1, round(limit / interval))          # a bound that needs no clock
    relooks = 0
    restless = False
    before = device.observe(screenshot=False)
    for _ in range(tries):
        sleep(interval)
        glance = device.observe(screenshot=False)
        if alike(before, glance):
            restless = restless or _layout(before) != _layout(glance)
            obs = read()                             # at rest: now the picture, once
            if alike(obs, glance):
                restless = restless or _layout(obs) != _layout(glance)
                return Look(obs, relooks, reads=tuple(reads), restless=restless)
            glance = obs                             # it moved again as the picture was taken
        before = glance
        relooks += 1
        if now() >= deadline:
            break
    obs = read()
    return Look(obs, relooks, settled=False, reads=tuple(reads), restless=restless)


def _layout(obs: Observation) -> tuple[object, ...]:
    """What is where, exactly: any change at all, ticking included, shows here. The
    keyboard is left out on purpose, here and in `alike`: it is not part of the app's
    layout. When it moves the app's elements move with it, and that is seen; when they do
    not, a tap aimed at them still lands."""
    return (obs.foreground,
            tuple((e.cls, e.resource_id, e.label, e.bounds, e.checked, e.enabled)
                  for e in obs.elements))
