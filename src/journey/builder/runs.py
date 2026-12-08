"""Reading what a run saved: its steps, its screens, its small JSON files.

A walk saves one folder per run (journey_core.workspace.RunSpace). The builder only reads
them; nothing here writes. A `lean` read keeps what it read while the file has not
changed, for the many quick looks the builder makes to learn which walk it would pick.
"""

import json
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from journey_core.screen import Observation
from journey_core.workspace import AppSpace, RunSpace
from journey_walker.explore import read_steps, read_tree


def runs_of(space: AppSpace) -> list[RunSpace]:
    """A space's runs, newest first."""
    if not space.runs.is_dir():
        return []
    return [RunSpace(p) for p in sorted((p for p in space.runs.iterdir() if p.is_dir()),
                                        reverse=True)]


def read_json(path: Path) -> dict[str, Any]:
    """A small JSON file a run keeps ({} when it is missing or not JSON)."""
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data


def steps_of(run: RunSpace, lean: bool) -> Sequence[dict[str, Any]]:
    """A run's steps. `lean`: kept from the last time the file was read, while it has not
    changed; they are only looked at then, never changed nor handed to a module."""
    return _kept(run, run.steps.name, "steps") if lean else read_steps(run)


def tree_of(run: RunSpace, file: str, lean: bool) -> Observation | None:
    """A saved screen, kept as `steps_of` keeps steps when `lean`."""
    return _kept(run, file, "tree") if lean and file else read_tree(run, file)


def _kept(run: RunSpace, file: str, kind: str) -> Any:
    try:
        seen = (run.root / file).stat()
    except OSError:
        return () if kind == "steps" else None
    return _read_once(str(run.root), file, kind, seen.st_mtime_ns, seen.st_size)


@lru_cache(maxsize=8192)
def _read_once(root: str, file: str, kind: str, mtime_ns: int, size: int) -> Any:
    run = RunSpace(Path(root))
    return tuple(read_steps(run)) if kind == "steps" else read_tree(run, file)
