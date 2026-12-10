"""The workspace's own record of journey's use: one event a line in
`<workspace>/telemetry/events.jsonl`, read back by `journey usage` and `journey share
--preview`. Nothing here sends anything."""

import fcntl
import json
import math
import os
import re
import secrets
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from journey_core.workspace import Workspace

NOTICE = ("journey: keeps a small record of its own use (commands, exit codes, counts; no "
          "names, paths or text) in {where}; nothing is sent. JOURNEY_TELEMETRY=off turns "
          "it off; docs/TELEMETRY.md says more.")


def _secret(path: Path, size: int) -> tuple[str, bool]:
    """The random hex kept in `path`, made (and True) when missing or damaged."""
    try:
        found = path.read_text(encoding="utf-8", errors="replace").strip()
        if re.fullmatch(f"[0-9a-f]{{{size * 2}}}", found):
            return found, False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    made = secrets.token_hex(size)
    path.write_text(made + "\n", encoding="utf-8")
    return made, True


def install_id(workspace: Workspace) -> str:
    """This workspace's random id, made the first time it is asked for. It says nothing
    about the person or the machine; deleting the file makes a new one. The first time,
    one line on stderr says what is kept and how to turn it off. The telemetry folder always
    has a `.gitignore`, and so does a workspace made just for it, so neither is committed
    by mistake."""
    new_home = not workspace.home.exists()
    made, new = _secret(workspace.install, 8)
    if new_home:
        (workspace.home / ".gitignore").write_text("*\n", encoding="utf-8")
    # the telemetry folder is journey's own: it is never committed, in a workspace made
    # by hand too (only written when missing, so a person's own file stays)
    ignore = workspace.install.parent / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    if new:
        print(NOTICE.format(where=workspace.telemetry.parent), file=sys.stderr)
    return made


def salt(workspace: Workspace) -> str:
    """A second random secret, kept beside the id and never recorded or sent: what an own
    app's hash is made with, so nobody holding the events can undo it."""
    return _secret(workspace.install.parent / "salt", 16)[0]


MAX_BYTES = 1_000_000                # the record kept: past this, the older half is dropped


def append(workspace: Workspace, envelope: dict[str, Any]) -> None:
    """Add one event. The record stays under MAX_BYTES: once past it, the older half of
    it is dropped (it is read back whole on every send, for the counters' totals).

    Adding and trimming happen under one lock on a file beside the record, so several
    journey commands ending together each keep their event and none reads a record that
    is half replaced."""
    path = workspace.telemetry
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(envelope, ensure_ascii=False, sort_keys=True) + "\n"
    with path.with_name(path.name + ".lock").open("w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)         # let go when the file is closed
        with path.open("a", encoding="utf-8") as f:
            f.write(line)
        if path.stat().st_size > MAX_BYTES:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            kept = lines[len(lines) // 2:]
            # a name of this writer's own: no two processes ever write the same part file
            part = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}.part")
            try:
                part.write_text("".join(row + "\n" for row in kept), encoding="utf-8")
                os.replace(part, path)           # all at once: never half a record
            finally:
                part.unlink(missing_ok=True)     # left only when the write failed


def read(workspace: Workspace, last: int = 0) -> list[dict[str, Any]]:
    """The recorded events, oldest first (the last `last` only, when given). A damaged
    line is skipped."""
    path = workspace.telemetry
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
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
            runs["moves"] += int(number(body.get("moves")))
            runs["cost_usd"] += number(body.get("cost_usd"))
            runs["seconds"] += number(body.get("seconds"))
    return {"events": len(events), "since": events[0].get("at", "") if events else "",
            "commands": dict(commands.most_common()), "failed": dict(failed),
            "errors": dict(errors), "walks": runs}


def number(value: Any) -> float:
    """A recorded number, or 0 when a damaged line holds something else."""
    try:
        found = float(value)
    except (TypeError, ValueError):
        return 0.0
    return found if math.isfinite(found) else 0.0
