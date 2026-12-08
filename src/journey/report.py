"""The end-of-run report: the dashboard page frozen with one run's state inside it.

It is one HTML file next to the run's screenshots, so it opens without a server. Each
journey's pictures are in the folder of the run that last walked it, so it is kept or
passed on with the whole `runs/` folder, not this run's folder alone (the report says so).
"""

from pathlib import Path
from typing import Any

from journey_core.book import write_atomic

from journey.live.page import build_page

# The report asks nothing of any server and loads only pictures from the runs beside it.
POLICY = ("default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; "
          "script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'")
CHARSET = '<meta charset="utf-8">'
FOOTER = '<footer class="credit">'
# a journey's pictures are in the folder of the run that last walked it, often not this one
TRAVEL = ("Pictures are read from the run folders beside this file: to pass the report on, "
          "pass on the whole <code>runs/</code> folder. · ")


def render_report(state: dict[str, Any]) -> str:
    # a report is of a finished run: the command that is writing it is not part of it
    page = build_page({**state, "activity": None, "following": "", "walks": []})
    policy = f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">'
    return page.replace(CHARSET, f"{CHARSET}\n{policy}", 1).replace(FOOTER, FOOTER + TRAVEL, 1)


def write_report(path: Path, state: dict[str, Any]) -> Path:
    write_atomic(path, render_report(state))
    return path
