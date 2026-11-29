"""The end-of-run report: the dashboard page frozen with one run's state inside it.

It is one HTML file next to the run's screenshots, so it opens without a server and can be
kept or passed on with the run folder.
"""

from pathlib import Path
from typing import Any

from journey.book import write_atomic
from journey.live.page import build_page


def render_report(state: dict[str, Any]) -> str:
    # a report is of a finished run: the command that is writing it is not part of it
    return build_page({**state, "activity": None, "following": "", "walks": []})


def write_report(path: Path, state: dict[str, Any]) -> Path:
    write_atomic(path, render_report(state))
    return path
