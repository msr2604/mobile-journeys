"""Second looks that run beside the walk instead of holding it up.

When the agent says a journey is completed, the verifier looks at the walk's last
screenshots (journey.explore.verifier). That check does not change what the explorer does
next, so the explorer starts the next journey at once and the check finishes in the
background. Its verdict goes into the book when it is ready; its cost is added to the next
step that is logged; and the run does not end until every check has come back.

A plan limit hit by a check stops the run like one hit by a move: it is raised at the next
move.
"""

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock

from journey.book import Book, Journey
from journey.errors import LLMError, PlanLimitError
from journey.explore.verifier import Verifier

log = logging.getLogger(__name__)

ACTOR = "verifier"
Shots = list[tuple[str, bytes]]


class SecondLooks:
    def __init__(self, verifier: Verifier, book: Book, background: bool = True) -> None:
        self._verifier = verifier
        self._book = book
        self._pool = ThreadPoolExecutor(1, "second-look") if background else None
        self._pending: list[Future[None]] = []
        self._lock = Lock()
        self._cost = 0.0
        self._error: PlanLimitError | None = None

    @property
    def max_shots(self) -> int:
        return self._verifier.max_shots

    def check(self, journey: Journey, shots: Callable[[], Shots]) -> None:
        """Check `journey`'s "completed" claim, in the background when that is on.
        `shots` reads the screenshots when the check runs."""
        if self._pool is None:
            self._run(journey, shots)
            return
        self._pending.append(self._pool.submit(self._run, journey, shots))

    def take_cost(self) -> float:
        """What the checks finished since the last call cost (and forget it)."""
        with self._lock:
            cost, self._cost = self._cost, 0.0
        return cost

    def raise_if_failed(self) -> None:
        """A plan limit hit by a check stops the run at the next move."""
        with self._lock:
            error, self._error = self._error, None
        if error is not None:
            raise error

    def finish(self) -> None:
        """Wait for every check still running."""
        for future in self._pending:
            future.result()
        self._pending.clear()
        if self._pool is not None:
            self._pool.shutdown(wait=True)

    def _run(self, journey: Journey, shots: Callable[[], Shots]) -> None:
        try:
            verdict = self._verifier.check(journey, shots())
            self._book.set_verdict(journey.id, verdict.confirmed, verdict.reason, ACTOR)
            with self._lock:
                self._cost += verdict.cost_usd
        except PlanLimitError as err:
            self._book.set_verdict(journey.id, False, "not checked: plan limit", ACTOR)
            with self._lock:
                self._error = err
        except (LLMError, OSError) as err:
            log.warning("second look at %s failed: %s", journey.id, err)
            self._book.set_verdict(journey.id, False, f"not checked: {str(err)[:120]}", ACTOR)
