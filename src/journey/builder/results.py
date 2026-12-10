"""The results file (`results.json`): reading it, writing it one build at a time, and
saying of each result whether the walk it was judged on is still the one to judge.

    journeys.<id>.results.<pick>     one module's result for one journey
    scorecard                        every finding laid against the WCAG 2.2 rules
"""

import fcntl
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from a11y_lens.module import LIGHT, read_verdict
from journey_core.book import read_book, write_json
from journey_core.errors import ConfigError
from journey_core.platform import ANDROID, PlatformProfile
from journey_core.workspace import AppSpace

from journey.builder.findings import Rules, scorecard
from journey.builder.plan import out_of_date
from journey.builder.saved import material


def read_results(space: AppSpace) -> dict[str, Any]:
    """Everything the modules have said about this app's journeys ({} when nothing yet)."""
    if not space.results.exists():
        return {}
    try:
        data = json.loads(space.results.read_text(encoding="utf-8"))
    except (OSError, ValueError):                # unreadable or not JSON: start afresh
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("journeys", {}), dict):
        return {}
    return in_todays_words(data)


def in_todays_words(results: dict[str, Any]) -> dict[str, Any]:
    """`results` with each verdict in today's words, changed in place: a result saved
    when a clean verdict was still worded "passes" reads "no problem found". For every
    reader of the file: a build, the scorecard, and the dashboard (`mark_judged_on`)."""
    for entry in (results.get("journeys") or {}).values():
        for found in (entry.get("results", {}) if isinstance(entry, dict) else {}).values():
            if isinstance(found, dict) and isinstance(found.get("verdict"), str):
                found["verdict"] = read_verdict(found["verdict"])
    return results


@contextmanager
def one_at_a_time(space: AppSpace) -> Iterator[None]:
    """Results are read, added to and written back, with model calls in between: two
    builds at once would each drop what the other found. So only one runs per app."""
    space.root.mkdir(parents=True, exist_ok=True)
    with (space.root / ".results.lock").open("w", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ConfigError("another build is running for this app; wait for it to "
                              "finish") from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def now() -> str:
    """The time, as every result records it."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def save(space: AppSpace, results: dict[str, Any], rules: Rules,
         book: dict[str, Any] | None = None) -> None:
    """Write the results back, with the scorecard worked out from those that count
    (`counted`; `book`: the app's journey list, read from `space` when not given)."""
    results["at"] = now()
    listed = book if book is not None else read_book(space)
    results["scorecard"] = scorecard(results, rules, counting(listed)).to_dict()
    write_json(space.results, results)


def counting(book: dict[str, Any] | None) -> set[str] | None:
    """The journeys that count: those the list has as completed, which is walked and in
    scope (one that needs an account, was removed, or ended blocked is not). None with
    no list: then every journey with a result counts."""
    if book is None:
        return None
    return {j["id"] for j in book.get("journeys", []) if j.get("status") == "completed"}


def counted(results: dict[str, Any], book: dict[str, Any] | None) -> dict[str, Any]:
    """The results that count: those of journeys the list has as completed. A journey
    walked again that ended another way (partial, blocked), or that was removed, keeps its
    results in the file, but they say nothing about the app as it was last walked, so they
    are left out of the scorecard and the counts. With no list, every result counts."""
    done = counting(book)
    if done is None:
        return results
    return {**results, "journeys": {jid: entry for jid, entry
                                    in (results.get("journeys") or {}).items() if jid in done}}


def mark_judged_on(space: AppSpace, results: dict[str, Any],
                   book: dict[str, Any] | None = None, platform: PlatformProfile = ANDROID,
                   rules: Rules | None = None) -> int:
    """Say on each result which walk it was judged on, and whether that walk is still the
    one to judge; return how many are not. `judged_on` is the kind of walk its run is ("the
    light walk", "the second pass", "the by-ear walk"; "" when it names no saved run).

    A result is out of date when its walk is older than the journey's light walk (the route
    every other way of seeing is compared with), or when a newer saved walk of its own kind
    would now be picked (`material`): the same rule (`plan.out_of_date`) by which `journey
    build` makes a walk again, so building again clears it. Each result gets
    `out_of_date` (True or False) and `out_of_date_why` (a few words, "" when current). Not
    written to the file: a walk made later makes a result out of date without touching it.

    `book`: the app's journey list (read from `space` when not given). Only the results
    that count (`counted`) are kept in `results` (not in the file) and told; with `rules`,
    the scorecard is worked out again from them, as the list stands now. A result that
    names no walk cannot be told and counts as current."""
    book = book if book is not None else read_book(space)
    in_todays_words(results)
    results["journeys"] = counted(results, book).get("journeys", {})
    if rules is not None:
        results["scorecard"] = scorecard(results, rules, counting(book)).to_dict()
    listed = {j["id"]: j for j in (book or {}).get("journeys", [])}
    picked: dict[tuple[str, str], str] = {}

    def newest(walk: str, journey: dict[str, Any]) -> str:
        if (walk, journey["id"]) not in picked:
            found = material(space, walk, journey, lean=True, platform=platform)
            picked[walk, journey["id"]] = found.run if found is not None else ""
        return picked[walk, journey["id"]]

    stale = 0
    for jid, entry in results.get("journeys", {}).items():
        journey = listed.get(jid)
        for found in (entry.get("results") or {}).values():
            if not isinstance(found, dict):
                continue
            walk, run, why = str(found.get("walk") or ""), str(found.get("run") or ""), ""
            found["judged_on"] = _kind_of_run(space, walk, run)
            found["build"] = build_of_run(space, walk, run)
            if journey is not None and walk:
                why = out_of_date(run, newest(walk, journey), newest(LIGHT, journey))
            found["out_of_date"], found["out_of_date_why"] = bool(why), why
            stale += bool(why)
    return stale


def _kind_of_run(space: AppSpace, walk: str, run: str) -> str:
    """What kind of walk the run `run` is, by where it is saved."""
    if not _a_run(run):
        return ""
    if (space.captures.runs / run).is_dir():
        return "the second pass"
    if (space.runs / run).is_dir() or (space.walk(LIGHT).runs / run).is_dir():
        return "the light walk"
    return f"the {walk} walk" if walk and (space.walk(walk).runs / run).is_dir() else ""


def build_of_run(space: AppSpace, walk: str, run: str) -> str:
    """The app build the run `run` was walked on, as its run.json says ("" when it is not
    saved or not recorded)."""
    if not _a_run(run):
        return ""
    for runs in (space.captures.runs, space.runs, space.walk(LIGHT).runs,
                 *((space.walk(walk).runs,) if walk else ())):
        try:
            meta = json.loads((runs / run / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        return str(meta.get("app_version") or "") if isinstance(meta, dict) else ""
    return ""


def builds_line(results: dict[str, Any]) -> str:
    """A warning when the results `mark_judged_on` marked were judged on walks of more than
    one build of the app ("" when not): a scorecard laid over two builds says less about
    either. It names how many results came from each."""
    builds: dict[str, int] = {}
    for entry in (results.get("journeys") or {}).values():
        for found in (entry.get("results") or {}).values():
            if isinstance(found, dict) and found.get("build"):
                builds[found["build"]] = builds.get(found["build"], 0) + 1
    if len(builds) < 2:
        return ""
    were = ", ".join(f"{n} on {b}" for b, n in sorted(builds.items()))
    return (f"these results come from {len(builds)} builds of the app ({were}): walk "
            "again with `--rewalk` to judge them all on one")


def _a_run(run: str) -> bool:
    """A run folder's name and nothing else (a hand-edited file must not reach elsewhere)."""
    return bool(run) and Path(run).name == run and run not in (".", "..")


def out_of_date_line(results: dict[str, Any], app_id: str) -> str:
    """The warning `journey build` and `journey scorecard` end with ("" when none), from
    the results `mark_judged_on` marked. It names the modules to build again, as `--with`
    takes them: a plain build runs only the default ones, and would not clear the rest."""
    stale = [key for entry in (results.get("journeys") or {}).values()
             for key, found in (entry.get("results") or {}).items()
             if isinstance(found, dict) and found.get("out_of_date")]
    if not stale:
        return ""
    were = "result was" if len(stale) == 1 else "results were"
    return (f"{len(stale)} {were} judged on an older walk: run `journey build {app_id} "
            f"--with {','.join(sorted(set(stale)))}` again")
