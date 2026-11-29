"""One read-only picture of an app: its journeys, what just changed, the source counts and
how far a run got. The dashboard, the terminal view and the report all show this.

Two things keep it cheap to ask for again and again:

- `state_token` is a fingerprint of the files behind the picture. A viewer that already has
  the picture for that token is told "nothing changed" without the picture being rebuilt.
- coverage is worked out once per (source map, step log) pair and remembered.

A walk made for modules (`journey build`) runs on a copy of the list in its own folder
(`walks/<walk>/`), so the real list does not show it. While one goes on, and nothing
else was asked for, the picture follows it: its list, its run, its screenshots and its
changes (`following`). When it ends, the picture is the real list again. Any walk made
for modules can also be asked for by name (`run="walk:plain"`), finished or not; `walks`
lists them for the run picker.
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from journey.book import read_book, read_events
from journey.catalog import App, Platform, all_apps
from journey.coverage import measure, seen_from_steps
from journey.explore.recorder import read_steps
from journey.lessons.lesson import Decision, LessonBook
from journey.live.feed import digest
from journey.research.estimate import chao1
from journey.source.model import SourceMap
from journey.workspace import AppSpace, RunSpace, Workspace

EVENT_LIMIT = 60          # raw events shown under "every event"
FEED_WINDOW = 600         # raw events the condensed feed is built from
ENDED = {"journey completed": "completed", "journey blocked": "blocked",
         "journey not_available": "not_found"}
STORES = ("play.google.com", "apps.apple.com")      # a store listing is the maker's own page
# A walk whose list has not changed for this long is not running any more (its process was
# killed before it could say it was done).
WALK_STALE_S = 900
MOVES_SHOWN = 60          # the agent's latest moves, for the log


def list_apps(ws: Workspace) -> list[dict[str, Any]]:
    """Every catalog app, with which platforms already have a journey list."""
    return [{"id": app.id, "name": app.name, "kind": app.kind, "account": app.account,
             "platforms": [p.value for p in Platform if ws.app(app, p).book.exists()]}
            for app in all_apps(ws.catalog)]


def app_state(ws: Workspace, app: App, platform: Platform, run_id: str = "",
              modules: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    """The picture for one run: `run_id`, or the latest run when it is empty or unknown.
    `modules`: the modules there are to pick from, as whoever starts the view describes
    them; this part shows them and knows none of them."""
    space = ws.app(app, platform)
    walk = module_walk(space)
    following = _followed(space, walk, run_id)
    shown = following or space          # whose list, runs and changes are shown
    run_space = following.latest_run() if following else _pick_run(space, run_id)
    latest = space.latest_run()
    steps = read_steps(run_space) if run_space else []
    book = read_book(shown)
    is_latest = (following is not None or run_space is None or latest is None
                 or run_space.root == latest.root)
    if book is not None and run_space is not None and not is_latest:
        _show_run(book, steps, run_space.root.name)
    source = _source_summary(space)
    events = read_events(shown, FEED_WINDOW)
    if book is not None:
        corrected = {e["journey_id"] for e in events
                     if e.get("actor") == "explorer" and e.get("kind") == "updated"}
        for journey in book.get("journeys", []):
            # the book remembers a correction for good; the feed only its last events
            journey["corrected"] = (journey["id"] in corrected
                                    or bool(journey.get("app_note")))
    return {
        "app": {"id": app.id, "name": app.name, "kind": app.kind, "platform": platform.value,
                "account": app.account, "first_party": [*app.sites, *STORES]},
        "book": book,
        "estimate": _estimate(book),
        "lessons": _lessons(ws),
        "results": _results(space),
        "modules": list(modules),
        "feed": digest(events),
        "events": read_events(shown, EVENT_LIMIT),
        "source": source,
        "run": _run(run_space, steps, is_latest),
        "runs": list_runs(space),
        "coverage": _coverage(space, run_space) if source and steps else None,
        "module_walk": walk,
        "following": following.root.name if following else "",
        "following_live": bool(following and walk and following.root.name == walk["walk"]),
        "walks": _walks(space, walk),
        # the moves of what is shown: the walk picked or followed, else the run
        "moves": _moves(space, None if following else walk, run_space, steps, book,
                        f"the {following.root.name} walk" if following else "this run"),
    }


WALK = "walk:"            # how a walk made for modules is asked for in place of a run


def _followed(space: AppSpace, walk: dict[str, Any] | None, run_id: str) -> AppSpace | None:
    """The walk whose own copy of the list is shown: the one asked for by name, else the
    one going on, unless a run of the real list was asked for. Only a walk that has a run."""
    if run_id.startswith(WALK):
        name = run_id.removeprefix(WALK)
        asked = space.walk(name) if name in {p.parent.name for p in _walk_books(space)} else None
        return asked if asked is not None and asked.latest_run() is not None else None
    if walk is None or (run_id and (space.runs / run_id).is_dir()):
        return None
    scratch = space.walk(walk["walk"])
    return scratch if scratch.latest_run() is not None else None


def _walks(space: AppSpace, walk: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Every walk made for modules that has a run, newest first: its name, whether it is
    going on, and when it last changed."""
    out = []
    for book_file in _walk_books(space):
        scratch = AppSpace(book_file.parent)
        if scratch.latest_run() is None:
            continue
        out.append({"walk": book_file.parent.name,
                    "live": walk is not None and walk["walk"] == book_file.parent.name,
                    "updated_at": str(_read_json(book_file).get("updated_at", ""))})
    return sorted(out, key=lambda w: (w["live"], w["updated_at"]), reverse=True)


def _moves(space: AppSpace, walk: dict[str, Any] | None, run_space: RunSpace | None,
           steps: list[dict[str, Any]], book: dict[str, Any] | None,
           shown_as: str = "this run") -> dict[str, Any] | None:
    """The agent's latest moves, newest last: those of the walk made for modules that is
    going on, else those of the run being shown."""
    if walk is not None:
        scratch = AppSpace(space.root / "walks" / walk["walk"])
        latest = scratch.latest_run()
        if latest is None:
            return None
        steps, book, where = read_steps(latest), read_book(scratch), f"the {walk['walk']} walk"
    elif run_space is not None:
        where = shown_as
    else:
        return None
    names = {j["id"]: j.get("name", j["id"]) for j in (book or {}).get("journeys", [])}
    return {"of": where, "count": len(steps), "items": [
        {"seq": s.get("seq"), "at": s.get("at", ""), "journey": names.get(
            str(s.get("journey_id") or ""), "looking around" if not s.get("journey_id") else ""),
         "screen": str(s.get("screen", ""))[:120], "action": str(s.get("action", ""))[:120],
         "outcome": str(s.get("outcome", ""))[:200], "thinking": str(s.get("thinking", ""))[:300],
         "replayed": bool(s.get("replayed")), "seconds": s.get("total_s") or s.get("seconds")}
        for s in steps[-MOVES_SHOWN:]]}


def module_walk(space: AppSpace, now: datetime | None = None) -> dict[str, Any] | None:
    """The walk made for modules that is going on now, or None: which walk, which journey
    it is on, and how many of its journeys have ended."""
    now = now or datetime.now(UTC)
    found = None
    for book_file in _walk_books(space):
        book = _read_json(book_file)
        if book.get("phase") != "explore":
            continue
        try:
            changed = datetime.strptime(str(book.get("updated_at", "")),
                                        "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except ValueError:
            continue
        if (now - changed).total_seconds() > WALK_STALE_S:
            continue
        journeys = [j for j in book.get("journeys", []) if isinstance(j, dict)]
        walking = next((j.get("name", "") for j in journeys if j.get("status") == "walking"), "")
        ended = sum(1 for j in journeys if j.get("status") not in ("proposed", "walking"))
        here = {"walk": book_file.parent.name, "journey": walking, "ended": ended,
                "total": len(journeys), "updated_at": book.get("updated_at", "")}
        if found is None or here["updated_at"] > found["updated_at"]:
            found = here
    return found


def _walk_books(space: AppSpace) -> list[Path]:
    folder = space.root / "walks"
    return sorted(folder.glob("*/book.json")) if folder.is_dir() else []


def state_token(ws: Workspace, app: App, platform: Platform, run_id: str = "") -> str:
    """Changes exactly when the picture would: built from the size and modification time of
    the files behind it, without reading them."""
    space = ws.app(app, platform)
    run_space = _pick_run(space, run_id)
    files = [space.book, space.events, space.source, ws.lessons, space.results,
             *_walk_books(space)]
    walk = module_walk(space)                # its moves are in the log
    shown = _followed(space, walk, run_id)
    for scratch in {s.root: s for s in (shown, walk and space.walk(walk["walk"])) if s}.values():
        latest = scratch.latest_run()
        files += [scratch.events, *([latest.meta, latest.steps] if latest is not None else [])]
    if run_space is not None:
        files += [run_space.meta, run_space.steps]
    runs = len(list(space.runs.iterdir())) if space.runs.is_dir() else 0
    parts = [f"{run_id}|{run_space.root.name if run_space else ''}|{runs}"]
    for path in files:
        try:
            stat = path.stat()
            parts.append(f"{stat.st_size}:{stat.st_mtime_ns}")
        except OSError:
            parts.append("-")
    return hashlib.sha1("|".join(parts).encode(), usedforsecurity=False).hexdigest()[:16]


def list_runs(space: AppSpace) -> list[dict[str, Any]]:
    """Every run of this app, newest first, with enough to tell them apart."""
    if not space.runs.is_dir():
        return []
    runs = []
    for folder in sorted((p for p in space.runs.iterdir() if p.is_dir()), reverse=True):
        meta = _read_json(RunSpace(folder).meta)
        runs.append({"run_id": folder.name, "started_at": meta.get("started_at", ""),
                     "finished_at": meta.get("finished_at", ""),
                     "moves": meta.get("moves", 0), "stopped": meta.get("stopped", "")})
    return runs


# ---- pieces --------------------------------------------------------------------------

def _lessons(ws: Workspace) -> dict[str, Any]:
    """Suggested changes to journey itself that are waiting for a person's decision."""
    waiting = [x for x in LessonBook(ws.lessons).all() if x.decision is Decision.PROPOSED]
    return {"to_review": len(waiting),
            "titles": [f"{x.title} ({x.confidence} confidence)" for x in waiting],
            # how widely each was seen, and why it should hold beyond one app
            "items": [{"title": x.title, "confidence": x.confidence, "reach": x.reach,
                       "apps": len(x.apps), "beyond": x.beyond} for x in waiting]}


def _estimate(book: dict[str, Any] | None) -> dict[str, Any] | None:
    """How many journeys research may have missed, from how often each was found."""
    if book is None:
        return None
    estimate = chao1(len(j.get("seen_by", ())) for j in book.get("journeys", [])
                     if j.get("origin") == "research" and j.get("status") != "removed")
    return estimate.to_dict() if estimate else None


def _pick_run(space: AppSpace, run_id: str) -> RunSpace | None:
    if run_id and Path(run_id).name == run_id and (space.runs / run_id).is_dir():
        return space.run(run_id)
    return space.latest_run()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _source_summary(space: AppSpace) -> dict[str, Any] | None:
    raw = _read_json(space.source)
    if not raw:
        return None
    source = SourceMap.from_dict(raw)
    return {**source.summary(), "notes": source.notes, "commit": source.commit}


def _coverage(space: AppSpace, run_space: RunSpace | None) -> dict[str, Any] | None:
    if run_space is None:
        return None
    try:
        key = (str(space.source), space.source.stat().st_mtime_ns,
               str(run_space.steps), run_space.steps.stat().st_size)
    except OSError:
        return None
    return _measured(*key)


@lru_cache(maxsize=64)
def _measured(source_path: str, source_mtime: int, steps_path: str,
              steps_size: int) -> dict[str, Any]:
    """Coverage for one (source map, step log) pair. The mtime and size are part of the
    key, so a new step or a new analysis is measured afresh and nothing else is."""
    source = SourceMap.from_dict(json.loads(Path(source_path).read_text(encoding="utf-8")))
    steps = read_steps(RunSpace(Path(steps_path).parent))
    return measure(source, seen_from_steps(steps)).to_dict()


def _run(run_space: RunSpace | None, steps: list[dict[str, Any]],
         is_latest: bool) -> dict[str, Any] | None:
    if run_space is None:
        return None
    timed = [s for s in steps if s.get("total_s")]
    n = len(timed) or 1
    walked = {s["journey_id"] for s in steps if s.get("action") in ENDED and s.get("journey_id")}
    return {
        **_read_json(run_space.meta), "run_id": run_space.root.name, "is_latest": is_latest,
        "moves": len(steps), "journeys_ended": len(walked),
        "model_seconds": round(sum(float(s.get("seconds") or 0) for s in steps), 1),
        "refused": sum(1 for s in steps if "refused by the guard" in s.get("outcome", "")),
        "missed": sum(1 for s in steps if s.get("prev_worked") == "no"),
        "spent": _spent(steps, float((_read_json(run_space.meta).get("extra") or {})
                                     .get("late_cost_usd") or 0)),
        # where a move's time goes, for runs that recorded it
        "timing": {"look_s": round(sum(s.get("look_s", 0) for s in timed) / n, 1),
                   "model_s": round(sum(s.get("seconds", 0) for s in timed) / n, 1),
                   "act_s": round(sum(s.get("act_s", 0) for s in timed) / n, 1),
                   "total_s": round(sum(s.get("total_s", 0) for s in timed) / n, 1)}
        if timed else None,
    }


def _results(space: AppSpace) -> dict[str, Any] | None:
    """What the modules have said about this app's journeys, and the scorecard made from
    it (None when no module has been run)."""
    found = _read_json(space.results)
    if not found.get("journeys"):
        return None
    return {"at": found.get("at", ""), "journeys": found["journeys"],
            "scorecard": found.get("scorecard")}


def _spent(steps: list[dict[str, Any]], late: float = 0.0) -> dict[str, Any] | None:
    """What the run's model calls took: tokens always, cost (at API list prices) only from
    steps that recorded it; older runs did not."""
    if not steps:
        return None
    costed = [s for s in steps if "cost_usd" in s]
    return {
        "tokens_in": sum(int(s.get("tokens_in") or 0) for s in steps),
        "tokens_out": sum(int(s.get("tokens_out") or 0) for s in steps),
        "cost_usd": round(sum(float(s["cost_usd"] or 0) for s in costed) + late, 2)
        if costed else None,
        "costed_moves": len(costed),
    }


def _show_run(book: dict[str, Any], steps: list[dict[str, Any]], run_id: str) -> None:
    """Make `book` show an earlier run: each journey gets the screenshots and the ending it
    had in that run, rebuilt from the run's step log. The book itself only keeps each
    journey's latest walk."""
    by_journey: dict[str, list[dict[str, Any]]] = {}
    for step in steps:
        if step.get("journey_id"):
            by_journey.setdefault(step["journey_id"], []).append(step)
    for journey in book.get("journeys", []):
        walked = by_journey.get(journey["id"], [])
        journey["in_run"] = bool(walked)
        if journey.get("run_id") == run_id:
            continue                      # its latest walk was in this run: already right
        journey["run_id"] = run_id
        journey["check"] = journey["stopped_by"] = ""     # those are the latest walk's
        journey["shots"] = [
            {"seq": i, "file": s.get("shot", ""), "thumb": s.get("thumb", ""),
             "screen": s.get("screen", ""), "action": s.get("action", ""), "note": ""}
            for i, s in enumerate(walked, 1)]
        if walked:
            last = walked[-1]
            journey["status"] = ENDED.get(last.get("action", ""), "partial")
            journey["outcome"] = last.get("outcome", "")
        elif journey["status"] not in ("out_of_scope", "removed"):
            journey["status"] = "proposed"
            journey["outcome"] = ""
