"""One read-only picture of an app: its journeys, what just changed, the source counts and
how far a run got. The dashboard, the terminal view and the report all show this.

Two things keep it cheap to ask for again and again:

- `state_token` is a fingerprint of the files behind the picture. A viewer that already has
  the picture for that token is told "nothing changed" without the picture being rebuilt.
- coverage is worked out once per (source map, step logs) and remembered.

Coverage is the app's: every walk of its list made on the app version walked last, all
together (`walk_runs`). A run that is asked for by name shows its own coverage, and so
does a walk made for modules that is followed.

What is going on right now is its own part of the picture (`activity`, from
journey.live.progress): the running command's steps and how far each is.

A walk made for modules (`journey build`) runs on a copy of the list in its own folder
(`walks/<walk>/`), so the real list does not show it. While one goes on, and nothing
else was asked for, the picture follows it: its list, its run, its screenshots and its
changes (`following`). When it ends, the picture is the real list again. Any walk made
for modules can also be asked for by name (`run="walk:light"`, or one run of it:
`run="walk:light/20261129T041328Z"`), finished or not.

`history` lists every run there is to look at, newest first: the runs of the whole list
and the runs of each walk made for modules, each with the `run=` that asks for it.
"""

import copy
import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from journey_core.book import read_book, read_events
from journey_core.record import read_steps, screen_reads, step_reads
from journey_core.workspace import AppSpace, RunSpace, Workspace
from journey_finder.estimate import chao1

from journey.activity import NOW, RUNNING
from journey.catalog import App, Platform, all_apps
from journey.coverage import measure_walks, seen_from_steps
from journey.lessons.lesson import Decision, LessonBook
from journey.live.feed import digest
from journey.live.progress import (
    guessed_running,
    module_walk,
    progress,
    running_record,
    walk_books,
    walk_of,
)
from journey.source import SourceMap

EVENT_LIMIT = 60          # raw events shown under "every event"
FEED_WINDOW = 600         # raw events the condensed feed is built from
ENDED = {"journey completed": "completed", "journey blocked": "blocked",
         "journey not_available": "not_found", "journey stopped": "partial"}
STORES = ("play.google.com", "apps.apple.com")      # a store listing is the maker's own page
MOVES_SHOWN = 60          # the agent's latest moves, for the log


def list_apps(ws: Workspace) -> list[dict[str, Any]]:
    """Every catalog app, with which platforms already have a journey list."""
    return [{"id": app.id, "name": app.name, "kind": app.kind, "account": app.account,
             "platforms": [p.value for p in Platform if ws.app(app, p).book.exists()]}
            for app in all_apps(ws.catalog)]


# Marks each module result with the walk it was judged on and whether it is out of date;
# returns how many are (builder.mark_judged_on). Given by whoever starts the view.
JudgedOn = Callable[[AppSpace, dict[str, Any]], int]


def app_state(ws: Workspace, app: App, platform: Platform, run_id: str = "",
              modules: Sequence[dict[str, Any]] = (),
              walks_about: Mapping[str, str] | None = None,
              judged_on: JudgedOn | None = None) -> dict[str, Any]:
    """The picture for one run: `run_id`, or the latest run when it is empty or unknown.
    `modules`: the modules there are to pick from, as whoever starts the view describes
    them; this part shows them and knows none of them. `walks_about`: what each walk is,
    in a sentence, by its name ("language" stands for every language walk). `judged_on`:
    marks which walk each result was judged on, and which are out of date (the builder
    knows which walk a build would judge; this part does not)."""
    space = ws.app(app, platform)
    activity = progress(space)
    walk = activity["walk"] if activity else ""      # the walk made for modules going on
    following = _followed(space, walk, run_id)
    shown = following or space          # whose list, runs and changes are shown
    run_space = _walk_run(following, run_id) if following else _pick_run(space, run_id)
    latest = shown.latest_run() if following else latest_full_run(space)
    steps = read_steps(run_space) if run_space else []
    book = read_book(shown)
    is_latest = run_space is None or latest is None or run_space.root == latest.root
    if book is not None and run_space is not None and not is_latest:
        _show_run(book, steps, run_space.root.name, _added(shown))
    if book is not None and run_space is not None:
        _other_looks(book, steps, run_space.root.name)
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
                "account": app.account, "first_party": [*app.sites, *STORES],
                # no repository for this platform: coverage cannot be measured at all
                "has_source": bool(app.repo(platform))},
        "book": book,
        "estimate": _estimate(book),
        "lessons": _lessons(ws),
        "results": _results(space, judged_on),
        "modules": list(modules),
        "feed": digest(events),
        "events": read_events(shown, EVENT_LIMIT),
        "source": source,
        "run": _run(run_space, steps, is_latest),
        "runs": list_runs(space),
        "history": _history(space, walk, _being_made(space, activity), walks_about),
        # which row of `history` is shown
        "showing": ("" if run_space is None else
                    f"{WALK}{following.root.name}/{run_space.root.name}" if following
                    else run_space.root.name),
        "coverage": _coverage(space, None if following or _opened(space, run_id)
                              else walk_runs(space), run_space) if source else None,
        "activity": activity,
        "following": following.root.name if following else "",
        "following_live": bool(following and following.root.name == walk),
        "walks": _walks(space, walk, walks_about),
        "walks_about": dict(walks_about or {}),
        # the moves of what is shown: the walk picked or followed, else the run
        "moves": _moves(run_space, steps, book,
                        ("the second pass" if following.root.name == "capture"
                         else f"the {following.root.name} walk") if following else "this run"),
    }


def _other_looks(book: dict[str, Any], steps: list[dict[str, Any]], run_id: str) -> None:
    """Give each screenshot of this run's journeys the other ways its screen was kept
    (dark mode, larger text, another language): `variants`, a name -> file map. A screen is
    kept the first time a journey reaches its kind, so every later shot of that kind of
    screen points at the same pictures."""
    by_kind: dict[str, dict[str, str]] = {}
    by_shot: dict[str, dict[str, str]] = {}
    for step in steps:
        kept = {name: look for name, look in (step.get("variants") or {}).items()
                if isinstance(look, dict) and look.get("same") is not False}
        files = {name: str(look.get("shot", "")) for name, look in kept.items()}
        # a picture names the frame it is of; older ones go by their step's
        frame = next((str(look["frame"]) for look in kept.values() if look.get("frame")),
                     str(step.get("screen_kind") or ""))
        if files and frame:
            by_kind.setdefault(frame, files)
    for step in steps:
        looks = by_kind.get(str(step.get("screen_kind") or ""))
        if looks and step.get("shot"):
            by_shot[str(step["shot"])] = looks
    for journey in book.get("journeys", []):
        if journey.get("run_id") != run_id:
            continue
        for shot in journey.get("shots", []):
            looks = by_shot.get(str(shot.get("file", "")))
            if looks:
                shot["variants"] = looks


WALK = "walk:"            # how a walk made for modules is asked for in place of a run


def _followed(space: AppSpace, walk: str, run_id: str) -> AppSpace | None:
    """The walk whose own copy of the list is shown: the one asked for by name, else the
    one going on, unless a run of the real list was asked for. Only a walk that has a run."""
    if run_id.startswith(WALK):
        name = run_id.removeprefix(WALK).partition("/")[0]
        asked = space.walk(name) if name in {p.parent.name for p in walk_books(space)} else None
        return asked if asked is not None and asked.latest_run() is not None else None
    if not walk or (run_id and (space.runs / run_id).is_dir()):
        return None
    scratch = space.walk(walk)
    return scratch if scratch.latest_run() is not None else None


def _walk_run(scratch: AppSpace, run_id: str) -> RunSpace | None:
    """The run of a walk that was asked for ("walk:light/20261129T041328Z"), else the
    walk's latest."""
    run = run_id.removeprefix(WALK).partition("/")[2] if run_id.startswith(WALK) else ""
    if _a_name(run) and (scratch.runs / run).is_dir():
        return scratch.run(run)
    return scratch.latest_run()


def _a_name(run: str) -> bool:
    """A run's folder name and nothing else: no path, and not "." or ".." (which are
    names too, of the folder itself and the one above it)."""
    return bool(run) and Path(run).name == run and run not in (".", "..")


def _named(name: str, known: Mapping[str, str] | None) -> bool:
    """Is this walk folder one of the walks there are today? ("language-fr" is "language")"""
    return not known or name in known or name.split("-", maxsplit=1)[0] in known


def _being_made(space: AppSpace, activity: dict[str, Any] | None) -> tuple[str, str] | None:
    """The run that the running command is making now: (the walk it is a run of, "" for a
    run of the whole list; when that step began). None when nothing runs, or when what
    runs makes no run (research, the source count, the modules judging)."""
    if not activity or activity.get("state") != RUNNING:
        return None
    step = next((s for s in activity.get("steps", []) if s.get("status") == NOW), None)
    key = str((step or {}).get("key", ""))
    if key == "explore":
        return "", str(step.get("started_at", "")) if step else ""
    if step is not None and key.startswith(WALK):
        return space.walk(key.removeprefix(WALK)).root.name, str(step.get("started_at", ""))
    return None


def _history(space: AppSpace, walk: str, making: tuple[str, str] | None,
             known: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Every run there is to look at, newest first. A row's `walk` is "" for a run of the
    whole list, else the walk made for modules it belongs to. `id` asks for it (`run=`).
    `walk`: the walk that is followed now, listed even when it is not a known one.
    `live`: it is the run being made now (`making`, see `_being_made`): the newest of
    its walk, not finished, and begun since that step did. A run that a crashed command
    left unfinished days ago is not live because something else runs today."""
    rows = [_history_row(folder, "") for folder in _run_folders(space)]
    newest = {"": rows[0]["run_id"] if rows else ""}
    for book_file in walk_books(space):
        name = book_file.parent.name
        if not (_named(name, known) or name == walk):
            continue
        made = [_history_row(folder, name) for folder in _run_folders(AppSpace(book_file.parent))]
        newest[name] = made[0]["run_id"] if made else ""
        rows += made
    for row in rows:
        row["live"] = (making is not None and row["walk"] == making[0]
                       and not row["finished_at"] and row["run_id"] == newest[row["walk"]]
                       and str(row["started_at"]) >= making[1])
    return sorted(rows, key=lambda r: (r["started_at"], r["run_id"]), reverse=True)


def _run_folders(space: AppSpace) -> list[Path]:
    if not space.runs.is_dir():
        return []
    return sorted((p for p in space.runs.iterdir() if p.is_dir()), reverse=True)


def _history_row(folder: Path, walk: str) -> dict[str, Any]:
    run = RunSpace(folder)
    meta = _read_json(run.meta)
    try:
        moves, journeys, cost = _brief(str(run.steps), run.steps.stat().st_size)
    except OSError:
        moves, journeys, cost = int(meta.get("moves") or 0), 0, None
    if cost is not None:                 # what was spent after the last move (second looks)
        cost = round(cost + float((meta.get("extra") or {}).get("late_cost_usd") or 0), 2)
    return {"id": f"{WALK}{walk}/{folder.name}" if walk else folder.name, "walk": walk,
            "run_id": folder.name, "started_at": meta.get("started_at", ""),
            "finished_at": meta.get("finished_at", ""), "stopped": meta.get("stopped", ""),
            "moves": moves, "journeys": journeys, "cost_usd": cost, "live": False}


@lru_cache(maxsize=512)
def _brief(steps_path: str, size: int) -> tuple[int, int, float | None]:
    """One run in three numbers: moves, journeys that ended, and what its model calls cost
    (None when it did not record cost). `size` is part of the key: a run that grew is
    counted afresh."""
    steps = read_steps(RunSpace(Path(steps_path).parent))
    ended = {s["journey_id"] for s in steps if s.get("action") in ENDED and s.get("journey_id")}
    spent = _spent(steps)
    return len(steps), len(ended), spent["cost_usd"] if spent else None


def _walks(space: AppSpace, walk: str,
           known: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Every walk made for modules that has a run, newest first: its name, whether it is
    going on, and when it last changed. When the walks there are were named (`known`),
    only those: a folder left by a walk that no longer exists under that name is not
    offered."""
    out = []
    for book_file in walk_books(space):
        scratch = AppSpace(book_file.parent)
        name = book_file.parent.name
        if scratch.latest_run() is None or not (_named(name, known) or name == walk):
            continue
        out.append({"walk": book_file.parent.name, "live": walk == book_file.parent.name,
                    "updated_at": str(_read_json(book_file).get("updated_at", ""))})
    return sorted(out, key=lambda w: (w["live"], w["updated_at"]), reverse=True)


def _moves(run_space: RunSpace | None, steps: list[dict[str, Any]],
           book: dict[str, Any] | None, where: str = "this run") -> dict[str, Any] | None:
    """The agent's latest moves in what is shown (a run, or a walk made for modules),
    newest last."""
    if run_space is None:
        return None
    names = {j["id"]: j.get("name", j["id"]) for j in (book or {}).get("journeys", [])}
    return {"of": where, "count": len(steps), "items": [
        {"seq": s.get("seq"), "at": s.get("at", ""), "journey": names.get(
            str(s.get("journey_id") or ""), "looking around" if not s.get("journey_id") else ""),
         "screen": str(s.get("screen", ""))[:120], "action": str(s.get("action", ""))[:120],
         "outcome": str(s.get("outcome", ""))[:200], "thinking": str(s.get("thinking", ""))[:300],
         "replayed": bool(s.get("replayed")), "seconds": s.get("total_s") or s.get("seconds")}
        for s in steps[-MOVES_SHOWN:]]}


def state_token(ws: Workspace, app: App, platform: Platform, run_id: str = "") -> str:
    """Changes when the picture would: built from the size and modification time of the
    files behind it, from whether the command that keeps the record is alive, and (for an
    app with no record) from whether something is still guessed to be going on, which
    ends by the clock and not by a file changing."""
    space = ws.app(app, platform)
    run_space = _pick_run(space, run_id)
    files = [space.book, space.events, space.source, ws.lessons, space.results,
             space.activity, space.root / "stop", *walk_books(space)]
    record = running_record(space)           # is its command alive? no file says so
    if record is not None:
        walk = walk_of(space, record)
    else:                                    # no record: a journey from before it existed
        guessed = module_walk(space)
        walk = guessed["walk"] if guessed else ""
    shown = _followed(space, walk, run_id)
    if shown is not None:
        latest = _walk_run(shown, run_id)
        files += [shown.events, *([latest.meta, latest.steps] if latest is not None else [])]
    if run_space is not None:
        files += [run_space.meta, run_space.steps]
    runs = len(list(space.runs.iterdir())) if space.runs.is_dir() else 0
    parts = [f"{run_id}|{run_space.root.name if run_space else ''}|{runs}|"
             f"{record is not None}|{walk}|{guessed_running(space)}"]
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
    """How many journeys research may have missed, from how often each was found. None
    when the list already holds more journeys than that (the walk found more in the app):
    the estimate is then plainly too low, and says nothing."""
    if book is None:
        return None
    live = [j for j in book.get("journeys", []) if j.get("status") != "removed"]
    estimate = chao1(len(j.get("seen_by", ())) for j in live if j.get("origin") == "research")
    if estimate is None or len(live) > estimate.estimated:
        return None
    return estimate.to_dict()


def _pick_run(space: AppSpace, run_id: str) -> RunSpace | None:
    if _opened(space, run_id):
        return space.run(run_id)
    return latest_full_run(space)


def latest_full_run(space: AppSpace) -> RunSpace | None:
    """The latest run of the whole list. A run that walked only some journeys named to it
    (`journey explore --journey`, which records them as `only`) is no full run: its moves
    and cost are not the app's. The latest run of all when every run is such a one."""
    for folder in _run_folders(space):                   # newest first
        run = RunSpace(folder)
        if not (_read_json(run.meta).get("extra") or {}).get("only"):
            return run
    return space.latest_run()


# The page is rebuilt on every change in the workspace, and most files in it (an old run's
# meta, the events of an app nobody is walking) have not changed since the last time: each is
# read again only when its size or modification time differs.
_JSON_SEEN: dict[Path, tuple[tuple[int, int], dict[str, Any]]] = {}
_ADDED_SEEN: dict[Path, tuple[tuple[int, int], dict[str, str]]] = {}
_SEEN_MAX = 4096


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def _read_json(path: Path) -> dict[str, Any]:
    stamp = _stamp(path)
    if stamp is None:
        return {}
    seen = _JSON_SEEN.get(path)
    if seen is not None and seen[0] == stamp:
        return copy.deepcopy(seen[1])        # a caller may change what it was given
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    found = data if isinstance(data, dict) else {}
    if len(_JSON_SEEN) >= _SEEN_MAX:
        _JSON_SEEN.clear()
    _JSON_SEEN[path] = (stamp, found)
    return copy.deepcopy(found)


def _source_summary(space: AppSpace) -> dict[str, Any] | None:
    raw = _read_json(space.source)
    if not raw:
        return None
    try:
        source = SourceMap.from_dict(raw)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None                      # damaged: `journey analyze` writes it again
    return {**source.summary(), "notes": source.notes, "commit": source.commit}


def _opened(space: AppSpace, run_id: str) -> bool:
    """Was one run of the list asked for by name?"""
    return _a_name(run_id) and (space.runs / run_id).is_dir()


def walk_runs(space: AppSpace) -> list[RunSpace]:
    """The runs whose coverage is the app's, oldest first: every walk of the list (the
    agent's explore runs, never the walks made for modules or the second pass, which have
    their own folders) made on the app version walked last, finished or not. A run that
    did not record the version counts only when none did."""
    runs = [(run, str(_read_json(run.meta).get("app_version") or ""))
            for run in map(RunSpace, reversed(_run_folders(space))) if _walked(run)]
    version = next((v for _, v in reversed(runs) if v), "")
    return [run for run, v in runs if v == version]


def _walked(run: RunSpace) -> bool:
    """Did the run make at least one step? (one just begun has nothing to count yet)"""
    try:
        return run.steps.stat().st_size > 0
    except OSError:
        return False


def _coverage(space: AppSpace, runs: Sequence[RunSpace] | None,
              run_space: RunSpace | None) -> dict[str, Any] | None:
    """The coverage of `runs` together, else of the one run shown. The key holds each
    file's size or modification time, so a new step or a new analysis is measured afresh
    and nothing else is."""
    picked = list(runs) if runs is not None else [run_space] if run_space is not None else []
    try:
        key = (str(space.source), space.source.stat().st_mtime_ns,
               tuple((str(run.steps), run.steps.stat().st_size) for run in picked))
    except OSError:
        return None
    if not any(size for _, size in key[2]):
        return None
    try:
        return _measured(*key)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # damaged or old
        return None                      # no numbers rather than no page


@lru_cache(maxsize=64)
def _measured(source_path: str, source_mtime: int,
              steps: tuple[tuple[str, int], ...]) -> dict[str, Any]:
    """Coverage for one source map and some step logs, all together."""
    source = SourceMap.from_dict(json.loads(Path(source_path).read_text(encoding="utf-8")))
    runs = [RunSpace(Path(path).parent) for path, _ in steps]
    coverage = measure_walks(source, [seen_from_steps(read_steps(run), source, run.root)
                                      for run in runs])
    return {**coverage.to_dict(), "runs": [run.root.name for run in runs]}


def _run(run_space: RunSpace | None, steps: list[dict[str, Any]],
         is_latest: bool) -> dict[str, Any] | None:
    if run_space is None:
        return None
    timed = [s for s in steps if s.get("total_s")]
    n = len(timed) or 1
    walked = {s["journey_id"] for s in steps if s.get("action") in ENDED and s.get("journey_id")}
    meta = _read_json(run_space.meta)
    return {
        **meta, "run_id": run_space.root.name, "is_latest": is_latest,
        "moves": len(steps), "journeys_ended": len(walked),
        "model_seconds": round(sum(float(s.get("seconds") or 0) for s in steps), 1),
        "refused": sum(1 for s in steps if "refused by the guard" in s.get("outcome", "")),
        "missed": sum(1 for s in steps if s.get("prev_worked") == "no"),
        "spent": _spent(steps, float((meta.get("extra") or {}).get("late_cost_usd") or 0)),
        # how long one read of the screen took: saved when the run ended, counted from the
        # step log while it goes on; None for runs from before reads were timed
        "screen_reads": (meta.get("extra") or {}).get("screen_reads")
        or screen_reads(step_reads(steps)),
        # where a move's time goes, for runs that recorded it
        "timing": {"look_s": round(sum(s.get("look_s", 0) for s in timed) / n, 1),
                   "model_s": round(sum(s.get("seconds", 0) for s in timed) / n, 1),
                   "act_s": round(sum(s.get("act_s", 0) for s in timed) / n, 1),
                   "total_s": round(sum(s.get("total_s", 0) for s in timed) / n, 1)}
        if timed else None,
    }


def _results(space: AppSpace, judged_on: JudgedOn | None = None) -> dict[str, Any] | None:
    """What the modules have said about this app's journeys, and the scorecard made from
    it (None when no module has been run). With `judged_on`, each result also says which
    walk it was judged on and whether it is out of date, and `out_of_date` counts those
    (None without it). It reads the app's own list as saved: not the one shown, which may
    have been made to show an earlier run. `judged_on` also leaves out the results of
    journeys that do not count (no longer completed), works the scorecard out again, and
    reads each verdict in today's words (a file saved before 0.2.2 says "passes")."""
    found = _read_json(space.results)
    stale = judged_on(space, found) if judged_on is not None and found else None
    if not found.get("journeys"):
        return None
    return {"at": found.get("at", ""), "journeys": found["journeys"],
            "scorecard": found.get("scorecard"), "out_of_date": stale}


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


# What an earlier run's step log can prove: the walk's own ending. The second look is not
# in the log, so a walk that said "done" is shown as said, not as confirmed.
SAID = {**ENDED, "journey completed": "unverified"}


def _added(space: AppSpace) -> dict[str, str]:
    """When each journey was first added to the list, from the app's events (read again
    only when the events file has changed)."""
    stamp = _stamp(space.events)
    seen = _ADDED_SEEN.get(space.events)
    if stamp is not None and seen is not None and seen[0] == stamp:
        return dict(seen[1])
    added: dict[str, str] = {}
    for event in read_events(space, 0):
        if event.get("kind") == "added" and event.get("journey_id"):
            added.setdefault(str(event["journey_id"]), str(event.get("at", "")))
    if stamp is not None:
        if len(_ADDED_SEEN) >= _SEEN_MAX:
            _ADDED_SEEN.clear()
        _ADDED_SEEN[space.events] = (stamp, added)
    return dict(added)


def _show_run(book: dict[str, Any], steps: list[dict[str, Any]], run_id: str,
              added: Mapping[str, str] | None = None) -> None:
    """Make `book` show an earlier run: each journey gets the screenshots and the ending it
    had in that run, rebuilt from the run's step log. The book itself only keeps each
    journey's latest walk. Journeys added after the run's last move (`added`: when each was
    added) were not on its list, so they are left out."""
    last_move = max((str(s.get("at", "")) for s in steps), default="")
    if added and last_move:
        book["journeys"] = [j for j in book.get("journeys", [])
                            if added.get(j["id"], "") <= last_move]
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
        journey["check"] = journey["stopped_by"] = journey["stop_note"] = ""  # the latest walk's
        journey["shots"] = [
            {"seq": i, "file": s.get("shot", ""), "thumb": s.get("thumb", ""),
             "screen": s.get("screen", ""), "action": s.get("action", ""), "note": ""}
            for i, s in enumerate(walked, 1)]
        if walked:
            last = walked[-1]
            journey["status"] = SAID.get(last.get("action", ""), "partial")
            journey["outcome"] = last.get("outcome", "")
        elif journey["status"] not in ("out_of_scope", "removed"):
            journey["status"] = "proposed"
            journey["outcome"] = ""
