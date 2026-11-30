"""The live feed, condensed. The event log records everything (every screenshot, every
progress line); a person watching wants to know what changed in the journey list.

`digest` turns raw events into a short list of rows:

- left out: screenshots (they are in the journey's strip), "now walking" and other routine
  progress lines, round-by-round phase lines
- grouped: a burst of research changes, or of tidy-up changes, becomes one row with counts
  ("Research: 12 added, 5 updated") and the names underneath
- kept one by one: what the explorer changed and why, how each walked journey ended (and
  what stopped it), and what the second look said about each "done" claim
- merged: a "done" claim and its second look are one row ("Done, confirmed")
"""

from collections.abc import Iterable, Mapping
from typing import Any

FINAL = {"completed": "Says it is done", "blocked": "Stopped at a safety limit",
         "not_found": "Not in the app", "partial": "Not finished"}
CHECKED = {"completed": "Done, confirmed", "unverified": "Said done, not confirmed"}
# why a walk stopped short, in words: one for each `book.Stopped` value
STOPPED = {"sign_in": "needs sign-in", "payment": "costs money", "publishing": "would publish",
           "guard": "the guard refused", "left_app": "another app took over",
           "missing_data": "the phone lacks something",
           "precondition": "a condition it needs does not hold",
           "not_offered": "the app does not offer it", "stuck": "no progress",
           "out_of_moves": "ran out of moves", "app_error": "the app showed an error",
           "interrupted": "the run was interrupted", "other": "other"}
VERB = {"added": "added", "updated": "updated", "removed": "removed"}
WHO = {"research": "Research", "consolidate": "Tidy-up", "explorer": "Explorer",
       "journey": "By hand"}


def digest(events: Iterable[Mapping[str, Any]], limit: int = 30) -> list[dict[str, Any]]:
    """The newest `limit` rows, oldest first. Each row: at, since, tone, title, detail,
    items. `since` is when the row began: it stays the same while a burst grows, so a
    viewer can tell "the same row, longer" from "a new row"."""
    rows: list[dict[str, Any]] = []
    for event in events:
        row = _row(event)
        if row is None:
            continue
        claim = row.pop("settles", "")
        if claim:                                  # the second look replaces the claim's row
            rows = [r for r in rows if r["title"] != claim]
        last = rows[-1] if rows else None
        if last is not None and row["group"] and last["group"] == row["group"]:
            last["items"].extend(row["items"])
            last["at"] = row["at"]
            continue
        rows.append(row)
    for row in rows:
        if row["group"]:
            _title_group(row)
        del row["group"]
    return rows[-limit:]


def _row(event: Mapping[str, Any]) -> dict[str, Any] | None:
    kind = str(event.get("kind", ""))
    actor = str(event.get("actor", "")).split(":")[0]
    summary = str(event.get("summary", ""))
    data = event.get("data") or {}
    base = {"at": event.get("at", ""), "since": event.get("at", ""), "detail": "",
            "items": [], "group": ""}
    if kind in VERB and actor in ("research", "consolidate", "journey"):
        # bursts from research and its tidy-up are grouped by who did what
        return {**base, "tone": kind, "title": "", "items": [f"{VERB[kind]}: {summary}"],
                "group": actor}
    if kind in VERB:                                   # the explorer: one row each, with why
        return {**base, "tone": kind, "detail": str(data.get("reason", "")),
                "title": f"{WHO.get(actor, actor)} {VERB[kind]}: {summary}"}
    if kind == "status" and data.get("check") and data.get("status") in CHECKED:
        name = summary.rsplit(":", 1)[0]          # the second look at a "completed" claim
        return {**base, "tone": str(data["status"]), "detail": str(data.get("outcome", "")),
                "title": f"{CHECKED[data['status']]}: {name}",
                "settles": f"{FINAL['completed']}: {name}"}
    if kind == "status" and data.get("status") in FINAL:
        name = summary.rsplit(":", 1)[0]
        why = STOPPED.get(str(data.get("stopped_by", "")), "")
        detail = str(data.get("stop_note") or data.get("outcome", ""))
        return {**base, "tone": "claimed" if data["status"] == "completed" else str(data["status"]),
                "detail": f"{why}: {detail}" if why and detail else why or detail,
                "title": f"{FINAL[data['status']]}: {name}"}
    if kind == "phase" and summary.split(":", maxsplit=1)[0].endswith("done"):
        stage, _, why = summary.partition(": ")
        return {**base, "tone": "stage", "detail": why,
                "title": f"{stage.removesuffix(' done').capitalize()} finished"}
    return None                                        # screenshots and routine progress


def _title_group(row: dict[str, Any]) -> None:
    who = WHO.get(row["group"], row["group"])
    names = row["items"]
    if len(names) == 1:
        row["title"] = f"{who} {names[0]}"
        row["items"] = []
        return
    counts = {verb: sum(1 for n in names if n.startswith(f"{verb}:")) for verb in VERB.values()}
    row["title"] = f"{who}: " + ", ".join(f"{n} {verb}" for verb, n in counts.items() if n)
    row["tone"] = next(verb for verb, n in counts.items() if n)
