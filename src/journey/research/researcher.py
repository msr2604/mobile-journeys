"""Stage 1: find the app's user journeys from public information.

Research runs in rounds. A round sends a few probes at once, each looking from a different
angle (a lens) with web search and fetch; every probe sees the list so far and returns only
its changes, which land in the book the moment the probe finishes (so the live views move
while research is still going). After a round, one tidy-up call merges duplicates.

It stops by the shared quiet rule (journey.stopping): two minutes without a new journey and
a whole round finished since. `MAX_ROUNDS` is a safety valve, not a target.

Two things make the list checkable rather than merely plausible:

- every source comes with a quote, and code opens the page and looks for it
  (journey.research.sources)
- every search that finds a journey is recorded on it, which gives a count of independent
  finds per journey and an estimate of how many journeys were missed
  (journey.research.estimate)
"""

import logging
import re
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from journey.book import Book, Journey, Origin, parse_ops, write_json
from journey.catalog import App, Platform
from journey.errors import LLMError, PlanLimitError
from journey.llm import LLM, Reply, Request, ask_with_retry
from journey.research import prompts
from journey.research.estimate import Estimate, chao1
from journey.research.lenses import GAP, Lens, rounds
from journey.research.sources import SourceChecker
from journey.stopping import QuietWindow
from journey.workspace import AppSpace

log = logging.getLogger(__name__)

MAX_ROUNDS = 12
MAX_FAILED_ROUNDS = 2            # rounds in a row with no answer at all before giving up
ACTOR = "research"
# "duplicate of <id>" as models write it: any case, the id bare or in brackets or quotes
_DUPLICATE_OF = re.compile(r"(?i)duplicate\s+of\s*[\[<(`'\"]*\s*([\w-]+)")
_ROUND = re.compile(r"^r(\d+):")
_RAW = re.compile(r"^round-(\d+)-")


@dataclass(frozen=True, slots=True)
class ResearchResult:
    rounds: int
    probes: int
    journeys: int
    stopped: str
    estimate: Estimate | None = None       # how many journeys there may be in all


class Researcher:
    def __init__(self, llm: LLM, book: Book, space: AppSpace, quiet: QuietWindow,
                 parallel: int = 4, should_stop: Callable[[], bool] = lambda: False,
                 checker: SourceChecker | None = None) -> None:
        self._checker = checker
        self._llm = llm
        self._book = book
        self._space = space
        self._quiet = quiet
        self._parallel = parallel
        self._should_stop = should_stop

    def run(self, app: App, platform: Platform) -> ResearchResult:
        plan = rounds(self._parallel)
        probes = 0
        stopped = f"safety valve: {MAX_ROUNDS} rounds"
        number = batch = failed = 0
        # round numbers go on from earlier research of this app, so a sighting ("r3:help")
        # and a kept reply file name always stand for one search
        before = self._rounds_so_far()
        for number in range(1, MAX_ROUNDS + 1):
            lenses = plan[batch] if batch < len(plan) else (GAP,)
            self._book.set_phase("research", f"round {before + number}: " +
                                 ", ".join(lens.key for lens in lenses), ACTOR)
            self._quiet.attempt_started()
            try:
                added, answered = self._round(app, platform, before + number, lenses)
            except PlanLimitError as err:
                stopped = f"paused: {err}"
                break
            if not answered:
                # no probe answered (the model or the network failed): that says nothing
                # about what is left to find, so the same lenses are tried again
                self._quiet.attempt_failed()
                failed += 1
                if failed >= MAX_FAILED_ROUNDS:
                    stopped = f"no answer from the model in {failed} rounds in a row"
                    break
                continue
            batch, failed = batch + 1, 0
            probes += len(lenses)
            self._quiet.attempt_finished(added)
            log.info("research round %d: %d new journeys (%d in the list)",
                     before + number, added, len(self._book.journeys))
            if self._checker is not None:
                self._book.set_phase("research", f"round {before + number}: checking sources",
                                     ACTOR)
                self._checker.check(self._book, blocked=app.source_hosts())
            if added:
                self._consolidate(app, platform, before + number)
            if self._should_stop():
                stopped = "stopped by a person"
                break
            if self._quiet.should_stop():
                stopped = (f"no new journey for {self._quiet.quiet_for:.0f} s "
                           f"(rule: {self._quiet.seconds:.0f} s)")
                break
        estimate = self.estimate()
        if estimate is not None:
            stopped += (f"; found {estimate.found} of an estimated "
                        f"{estimate.estimated:.0f} journeys")
        self._book.set_phase("research done", stopped, ACTOR)
        return ResearchResult(number, probes, len(self._book.journeys), stopped, estimate)

    def _rounds_so_far(self) -> int:
        """The highest round number earlier research used: in the book's sightings, or in
        the reply files it kept."""
        seen = [int(m.group(1)) for j in (*self._book.journeys, *self._book.removed)
                for s in j.seen_by if (m := _ROUND.match(s))]
        folder = self._space.research
        kept = [int(m.group(1)) for p in (folder.iterdir() if folder.is_dir() else ())
                if (m := _RAW.match(p.name))]
        return max([0, *seen, *kept])

    def estimate(self) -> Estimate | None:
        return chao1(len(j.seen_by) for j in self._book.journeys
                     if j.origin is Origin.RESEARCH)

    # ---- one round -----------------------------------------------------------------
    def _round(self, app: App, platform: Platform, number: int,
               lenses: tuple[Lens, ...]) -> tuple[int, int]:
        """Run the round's probes at once; apply each one's changes as it finishes.
        Returns (new journeys, probes that answered)."""
        known = self._book.journeys
        added = answered = 0
        limit: PlanLimitError | None = None
        with ThreadPoolExecutor(max_workers=len(lenses)) as pool:
            futures: dict[Future[Reply], Lens] = {
                pool.submit(self._probe, app, platform, lens, known): lens for lens in lenses}
            for future in as_completed(futures):
                lens = futures[future]
                try:
                    reply = future.result()
                except PlanLimitError as err:
                    limit = err
                    continue
                except LLMError as err:
                    log.warning("research probe %s failed: %s", lens.key, err)
                    continue
                self._keep_raw(number, lens, reply)
                answered += 1
                added += self._apply(reply, f"{ACTOR}:{lens.key}", f"r{number}:{lens.key}")
        if limit is not None and answered == 0:
            raise limit
        return added, answered

    def _probe(self, app: App, platform: Platform, lens: Lens,
               known: list[Journey]) -> Reply:
        request = Request(
            system=prompts.SYSTEM,
            prompt=prompts.probe_prompt(app, platform, lens.brief, known,
                                        self._book.removed),
            schema=prompts.REPLY_SCHEMA, web=True,
            blocked_domains=(*prompts.BLOCKED_DOMAINS, *app.source_hosts()))
        return ask_with_retry(self._llm, request)

    def _apply(self, reply: Reply, actor: str, sighting: str) -> int:
        """Apply one probe's changes, and note every journey the probe found evidence for."""
        added = 0
        for op in parse_ops(reply.data.get("ops")):
            event = self._book.apply(op, actor, Origin.RESEARCH, sighting)
            if event is not None and event.kind == "added":
                added += 1
        also = reply.data.get("also_found")
        for journey_id in also if isinstance(also, list) else []:
            if isinstance(journey_id, str):
                self._book.mark_seen(journey_id, sighting)
        return added

    def _consolidate(self, app: App, platform: Platform, number: int) -> None:
        """Merge duplicates the parallel probes created. Adds are ignored: tidy-up only."""
        self._book.set_phase("research", f"round {number}: tidying the list", ACTOR)
        request = Request(
            system=prompts.CONSOLIDATE_SYSTEM,
            prompt=prompts.consolidate_prompt(app, platform, self._book.journeys),
            schema=prompts.REPLY_SCHEMA)
        try:
            reply = ask_with_retry(self._llm, request)
        except LLMError as err:           # tidy-up is best effort; research goes on
            log.warning("tidy-up after round %d failed: %s", number, err)
            return
        for op in parse_ops(reply.data.get("ops")):
            if op.op == "add":
                continue
            same = _DUPLICATE_OF.search(op.reason) if op.op == "remove" else None
            if same is not None:
                keep = self._book.get(same.group(1).lower())
                if keep is None or not keep.status.live or keep.id == op.id:
                    # the one to keep is gone (A and B each named as the other's
                    # duplicate) or unknown: removing this one too would lose the task
                    continue
                self._book.absorb(keep.id, op.id)    # the kept one takes over the evidence
            self._book.apply(op, "consolidate", Origin.RESEARCH)

    def _keep_raw(self, number: int, lens: Lens, reply: Reply) -> None:
        write_json(self._space.research / f"round-{number:02d}-{lens.key}.json", {
            "prompt_version": prompts.VERSION, "lens": lens.key, "model": reply.model,
            "seconds": reply.seconds, "tokens_in": reply.tokens_in,
            "tokens_out": reply.tokens_out, "reply": reply.data})
