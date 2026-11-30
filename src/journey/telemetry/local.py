"""The workspace's own record of journey's use: one event a line in
`<workspace>/telemetry/events.jsonl`, read back by `journey usage` and `journey share
--preview`. Nothing here sends anything."""

import json
import secrets
from collections import Counter
from typing import Any

from journey.workspace import Workspace


def install_id(workspace: Workspace) -> str:
    """This workspace's random id, made the first time it is asked for. It says nothing
    about the person or the machine; deleting the file makes a new one."""
    path = workspace.install
    try:
        found = path.read_text(encoding="utf-8").strip()
        if found:
            return found
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    made = secrets.token_hex(8)
    path.write_text(made + "\n", encoding="utf-8")
    return made


def append(workspace: Workspace, envelope: dict[str, Any]) -> None:
    path = workspace.telemetry
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(envelope, ensure_ascii=False, sort_keys=True) + "\n")


def read(workspace: Workspace, last: int = 0) -> list[dict[str, Any]]:
    """The recorded events, oldest first (the last `last` only, when given). A damaged
    line is skipped."""
    path = workspace.telemetry
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and isinstance(event.get("body"), dict):
            events.append(event)
    return events[-last:] if last else events


def usage(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Totals over recorded events: commands and how they ended, errors by type, and the
    walks' moves, cost and time."""
    commands: Counter[str] = Counter()
    failed: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    runs = {"runs": 0, "moves": 0, "cost_usd": 0.0, "seconds": 0.0}
    for event in events:
        body = event["body"]
        if event.get("kind") == "command":
            name = str(body.get("command", "?"))
            commands[name] += 1
            if body.get("exit_code"):
                failed[name] += 1
        elif event.get("kind") == "error":
            errors[str(body.get("type", "?"))] += 1
        elif event.get("kind") == "run_summary":
            runs["runs"] += 1
            runs["moves"] += int(body.get("moves", 0))
            runs["cost_usd"] += float(body.get("cost_usd", 0.0))
            runs["seconds"] += float(body.get("seconds", 0.0))
    return {"events": len(events), "since": events[0].get("at", "") if events else "",
            "commands": dict(commands.most_common()), "failed": dict(failed),
            "errors": dict(errors), "walks": runs}
