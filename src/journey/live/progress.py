"""What is going on right now, for the views.

A command writes down its plan and where it is (journey.activity). This reads that record
and fills in how far the step in hand is from the journey list that step works on: a walk
made for modules from that walk's own copy of the list, the walk of the whole list and
research from the real one. The result is one picture the dashboard and the terminal show
as it is:

    {"title": "Modules run", "state": "running", "started_at": ..., "walk": "dark",
     "steps": [{"key": "walk:light", "label": "Light walk", "status": "done", "done": 30,
                "total": 30, ...},
               {"key": "walk:dark", "label": "Dark walk", "status": "now", "done": 12,
                "total": 30, "item": "Save an article", ...},
               {"key": "judge", "label": "Modules", "status": "todo", ...}]}

`state` is "running" while the command is alive (it holds the record's lock); "done",
"paused", "failed" or "stopped" as the command said when it ended; "died" when it is
gone and never said how it ended.

When there is a record, it is all that is gone by: a command that has ended is never shown
as running because a file changed lately. Only an app with no record at all (its last
command was a journey from before the record existed) is guessed the old way, from a
journey list that says it is being walked and changed in the last quarter of an hour
(`inferred`: true).
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from journey_core.workspace import AppSpace

from journey.activity import DONE, NOW, RUNNING, live, read

DIED = "died"
WALK = "walk:"            # the key of a step that is a walk made for modules
# A journey list that has not changed for this long is not being worked on any more: used
# only when there is no record to go by.
STALE_S = 900
OUT = ("out_of_scope", "removed")
NOT_ENDED = ("proposed", "walking")


def progress(space: AppSpace, now: datetime | None = None) -> dict[str, Any] | None:
    """The picture of what the command working on this app is doing, or last did; None
    when there is nothing to say."""
    record = read(space.activity)
    if record is None:                           # no record to go by: guess
        return _inferred(space, now or datetime.now(UTC))
    if live(space.activity, record):
        return _picture(space, record, RUNNING)
    return _picture(space, record, str(record.get("state") or DONE)
                    if record.get("ended_at") else DIED)


def running_record(space: AppSpace) -> dict[str, Any] | None:
    """The record alone, when its command is alive (cheap: for the state's fingerprint)."""
    record = read(space.activity)
    return record if live(space.activity, record) else None


def guessed_running(space: AppSpace, now: datetime | None = None) -> bool:
    """With no record at all, is something guessed to be going on? A guess ends by the
    clock, not by a file changing, so the state's fingerprint has to ask."""
    if read(space.activity) is not None:
        return False
    return _inferred(space, now or datetime.now(UTC)) is not None


def walk_of(space: AppSpace, record: dict[str, Any] | None) -> str:
    """The folder of the walk made for modules that the record is on ("" when it is on
    something else)."""
    for step in (record or {}).get("steps", []):
        if step.get("status") == NOW and str(step.get("key", "")).startswith(WALK):
            return space.walk(str(step["key"]).removeprefix(WALK)).root.name
    return ""


def _picture(space: AppSpace, record: dict[str, Any], state: str) -> dict[str, Any]:
    steps = [_step(space, s) for s in record.get("steps", []) if isinstance(s, dict)]
    changed = max([str(record.get("updated_at", "")), *(s["changed"] for s in steps)])
    on_walk = next((s for s in steps if s["status"] == NOW and s["key"].startswith(WALK)
                    and s["fresh"]), None)
    for s in steps:                          # working notes, not part of the picture
        del s["changed"], s["fresh"]
    return {
        "command": str(record.get("command", "")), "title": str(record.get("title", "")),
        "state": state, "outcome": str(record.get("outcome", "")), "inferred": False,
        "started_at": str(record.get("started_at", "")), "updated_at": changed,
        "ended_at": str(record.get("ended_at", "")),
        "stop_requested": state == RUNNING and (space.root / "stop").exists(),
        "steps": steps,
        # the walk made for modules that is going on and has something to show
        "walk": space.walk(on_walk["key"].removeprefix(WALK)).root.name
        if state == RUNNING and on_walk else "",
    }


def _step(space: AppSpace, raw: dict[str, Any]) -> dict[str, Any]:
    """One step as the views show it. A step that works through a journey list gets its
    numbers from that list, but only once the list is this step's own (a walk's copy is
    left over from the walk before until the new walk has begun)."""
    key, status = str(raw.get("key", "")), str(raw.get("status", ""))
    started = str(raw.get("started_at", ""))
    step = {"key": key, "label": str(raw.get("label", key)), "status": status,
            "started_at": started, "ended_at": str(raw.get("ended_at", "")),
            "done": _number(raw.get("done")), "total": _number(raw.get("total")),
            "item": str(raw.get("item", "")), "changed": "", "fresh": False}
    if not started:
        return step
    if key.startswith(WALK):
        book = _read(space.walk(key.removeprefix(WALK)).book)
    elif key in ("explore", "research"):
        book = _read(space.book)
    else:
        return step
    if str(book.get("updated_at", "")) < started:
        return step
    journeys = [j for j in book.get("journeys", []) if isinstance(j, dict)
                and j.get("status") not in OUT]
    step["changed"], step["fresh"] = str(book.get("updated_at", "")), True
    if key == "research":
        step["done"], step["total"] = len(journeys), 0
        step["item"] = str(book.get("phase_detail", "")) if status == NOW else ""
        return step
    step["total"] = len(journeys)
    ended = [j for j in journeys if j.get("status") not in NOT_ENDED]
    step["done"] = len(ended)
    # what ended in this step: a walk that goes on from an earlier one starts with many done,
    # and only these say how fast this step goes
    here = sum(1 for j in ended if str(j.get("updated_at", "")) >= started)
    step["ended_here"] = here
    named = _number(raw.get("total"))
    if key == "explore" and named:           # a walk of named journeys: the others are not
        # this step's, and a named one keeps its earlier verdict until its own walk starts
        step["total"], step["done"] = named, min(here, named)
    walking = next((str(j.get("name", "")) for j in journeys if j.get("status") == "walking"), "")
    looking = str(book.get("phase_detail", "")) if book.get("phase") == "explore" else ""
    step["item"] = (walking or looking) if status == NOW else ""
    return step


def _number(value: Any) -> int:
    return value if isinstance(value, int) and value >= 0 else 0


def _read(path: Path) -> dict[str, Any]:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


# ---- with no record to go by -------------------------------------------------------------------

def walk_label(folder: str) -> str:
    """"large-text" -> "Large text walk"; the second pass ("capture") by its own name, as
    the build's plan calls it."""
    if folder == "capture":
        return "Second pass (pictures)"
    name = folder.replace("-", " ")
    return f"{name[:1].upper()}{name[1:]} walk"


def module_walk(space: AppSpace, now: datetime | None = None) -> dict[str, Any] | None:
    """Guessed from the walks' own lists: the walk made for modules that says it is being
    walked and changed lately. Which walk, which journey it is on, how many have ended."""
    now = now or datetime.now(UTC)
    found = None
    for book_file in walk_books(space):
        book = _read(book_file)
        if book.get("phase") != "explore" or not _lately(book, now):
            continue
        journeys = [j for j in book.get("journeys", []) if isinstance(j, dict)]
        walking = next((j.get("name", "") for j in journeys if j.get("status") == "walking"), "")
        ended = sum(1 for j in journeys if j.get("status") not in NOT_ENDED)
        here = {"walk": book_file.parent.name, "journey": walking, "ended": ended,
                "total": len(journeys), "updated_at": book.get("updated_at", "")}
        if found is None or here["updated_at"] > found["updated_at"]:
            found = here
    return found


def walk_books(space: AppSpace) -> list[Path]:
    return space.walk_books()


def _lately(book: dict[str, Any], now: datetime) -> bool:
    try:
        changed = datetime.strptime(str(book.get("updated_at", "")),
                                    "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return False
    return (now - changed).total_seconds() <= STALE_S


def _inferred(space: AppSpace, now: datetime) -> dict[str, Any] | None:
    walk = module_walk(space, now)
    if walk is not None:
        step = {"key": WALK + walk["walk"], "label": walk_label(walk["walk"]), "status": NOW,
                "started_at": "", "ended_at": "", "done": walk["ended"],
                "total": walk["total"], "item": walk["journey"]}
        return _guess("build", "Modules run", step, walk["updated_at"], walk["walk"],
                      space)
    judging = _judging(space, now)
    if judging is not None:
        return judging
    book = _read(space.book)
    phase = book.get("phase")
    if phase not in ("explore", "research") or not _lately(book, now):
        return None
    journeys = [j for j in book.get("journeys", []) if isinstance(j, dict)
                and j.get("status") not in OUT]
    done = sum(1 for j in journeys if j.get("status") not in NOT_ENDED)
    step = {"key": phase, "label": "Walk the app" if phase == "explore" else "Research",
            "status": NOW, "started_at": "", "ended_at": "",
            "done": done if phase == "explore" else len(journeys),
            "total": len(journeys) if phase == "explore" else 0,
            "item": str(book.get("phase_detail", ""))}
    title = "Walk of the app" if phase == "explore" else "Research"
    return _guess(str(phase), title, step, str(book.get("updated_at", "")), "", space)


def _judging(space: AppSpace, now: datetime) -> dict[str, Any] | None:
    """Guessed from the results file: a build whose walks are over saves it after every
    journey it judges. Going on when it changed lately; the journeys judged are those with
    a result newer than the last walk, out of as many as that walk had."""
    results = _read(space.results)
    if not _lately({"updated_at": results.get("at", "")}, now):
        return None
    entries = [e for e in results.get("journeys", {}).values() if isinstance(e, dict)]
    # the walks these results were judged on: another walk made meanwhile is not this build's
    judged_on = {space.walk(str(r.get("walk", ""))).root.name for e in entries
                 for r in e.get("results", {}).values() if isinstance(r, dict) and r.get("walk")}
    walks = [_read(book) for book in walk_books(space) if book.parent.name in judged_on]
    last = max(walks, key=lambda book: str(book.get("updated_at", "")), default=None)
    if last is None:
        return None
    since = str(last.get("updated_at", ""))
    judged = sum(1 for entry in entries
                 if any(str(r.get("at", "")) > since
                        for r in entry.get("results", {}).values() if isinstance(r, dict)))
    total = len([j for j in last.get("journeys", []) if isinstance(j, dict)])
    step = {"key": "judge", "label": "Modules", "status": NOW, "started_at": since,
            "ended_at": "", "done": min(judged, total), "total": total, "item": ""}
    return _guess("build", "Modules run", step, str(results.get("at", "")), "", space)


def _guess(command: str, title: str, step: dict[str, Any], changed: str, walk: str,
           space: AppSpace) -> dict[str, Any]:
    return {"command": command, "title": title, "state": RUNNING, "outcome": "",
            "inferred": True, "started_at": "", "updated_at": changed, "ended_at": "",
            "stop_requested": (space.root / "stop").exists(), "steps": [step], "walk": walk}
