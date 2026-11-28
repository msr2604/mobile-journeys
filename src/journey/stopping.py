"""When to stop looking: "nothing new for the last two minutes".

Both loops (research and exploration) use the same rule. For research, "new" is a new
journey. For exploration it is a new journey *or* a kind of screen not seen before in the
run, so the explorer does not stop while it is still reaching new parts of the app. A
model call can take longer than the window itself, so the rule has two parts, and both
must hold:

1. `seconds` have passed since the last new thing, and
2. at least one whole attempt (a research round, an explorer move) started *and* finished
   after that.

Without (2) a slow call would end the loop before anything had a chance to find more.
The clock is passed in, so tests run in no time.
"""

import time
from collections.abc import Callable


class QuietWindow:
    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.seconds = seconds
        self._clock = clock
        self._last_new = clock()
        self._attempts_since_new = 0
        self._attempt_started: float | None = None

    def attempt_started(self) -> None:
        self._attempt_started = self._clock()

    def attempt_finished(self, new_journeys: int, new_screens: int = 0) -> None:
        """Record one finished attempt and how many new journeys (and, for the explorer,
        kinds of screen not seen before) it found."""
        started, self._attempt_started = self._attempt_started, None
        if new_journeys > 0 or new_screens > 0:
            self._last_new = self._clock()
            self._attempts_since_new = 0
        elif started is None or started >= self._last_new:
            self._attempts_since_new += 1

    def attempt_failed(self) -> None:
        """The attempt gave no answer at all (the model or the network failed). It is not
        evidence that there is nothing left to find, so it does not count."""
        self._attempt_started = None

    def restart(self) -> None:
        """Start a fresh window (the explorer does this when it begins to look around)."""
        self._last_new = self._clock()
        self._attempts_since_new = 0

    @property
    def quiet_for(self) -> float:
        return self._clock() - self._last_new

    def should_stop(self) -> bool:
        return self.quiet_for >= self.seconds and self._attempts_since_new >= 1
