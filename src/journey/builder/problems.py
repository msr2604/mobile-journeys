"""The findings of `results.json` as problems for the WCAG 2.1 report, and their pictures.

The report knows no results file and no walk: this reads both and hands it plain data.
"""

import re
from collections.abc import Callable
from typing import Any

from a11y_lens.module import BLOCKS, HINT, SERIOUS, UNKNOWN, Step, in_view
from journey_core.book import read_book
from journey_core.imaging import shrink_to_jpeg
from journey_core.platform import PlatformProfile
from journey_core.workspace import AppSpace

from journey.builder.saved import material
from journey.builder.steps import Material
from journey.wcag21 import Picture, Problem

PICTURE_SIDE = 900                   # pixels: enough to see the problem in a report
STEP = re.compile(r"step (\d+) · (.*)", re.S)
QUOTED = re.compile(r"“([^”]{2,}?)”|\"([^\"]{2,}?)\"|(?<!\w)'([^']{2,}?)'(?!\w)")


def problems(results: dict[str, Any]) -> list[Problem]:
    """Every finding that is not a hint, each once, with the journeys that show it."""
    first: dict[tuple[str, str, str], dict[str, Any]] = {}
    for jid, entry in (results.get("journeys") or {}).items():
        for key, found in (entry.get("results") or {}).items():
            if not isinstance(found, dict) or not found.get("module") \
                    or found.get("verdict") == UNKNOWN:
                continue
            for f in found.get("findings", []):
                if not isinstance(f, dict) or not f.get("kind") or f.get("severity") == HINT:
                    continue
                severity, detail = f.get("severity", SERIOUS), str(f.get("detail", ""))
                one = first.setdefault((found["module"], f["kind"], detail), {
                    "where": _screen(str(f.get("where", ""))), "breaks": False, "blocks": False,
                    "by_model": bool(f.get("by_model")), "journeys": {},
                    "source": (jid, str(found.get("walk", "")), str(found.get("run", "")),
                               str(f.get("where", "")), key.partition(":")[2])})
                one["breaks"] |= severity in (BLOCKS, SERIOUS)
                one["blocks"] |= severity == BLOCKS
                one["journeys"][str(entry.get("name") or jid)] = None
    out = []
    for (check, kind, detail), one in first.items():
        way = one["source"][4]
        where = f"{one['where']} ({way})" if way else one["where"]
        out.append(Problem(check, kind, detail, where, one["breaks"], one["blocks"],
                           one["by_model"], tuple(one["journeys"]), one["source"]))
    return out


def pictures(space: AppSpace, platform: PlatformProfile) -> Callable[[Problem], Picture | None]:
    """What finds the picture of a problem: the screen it was seen on, in the walk it was
    judged on. None when that walk is no longer saved, never another walk's picture."""
    listed = {j["id"]: j for j in (read_book(space) or {}).get("journeys", [])}
    walks: dict[tuple[str, str], Material | None] = {}

    def picture(problem: Problem) -> Picture | None:
        jid, walk, run, where, _ = problem.source
        if (jid, walk) not in walks:
            walks[jid, walk] = material(space, walk, listed[jid], platform=platform) \
                if jid in listed and walk else None
        found = walks[jid, walk]
        if found is None or found.run != run:
            return None
        step = _step(found.walked.steps, where)
        if step is None or step.picture is None:
            return None
        try:
            jpeg = shrink_to_jpeg(step.picture(), PICTURE_SIDE)
        except OSError:                          # the picture was deleted
            return None
        return Picture(jpeg, _place(step, problem.detail)) if jpeg else None
    return picture


def _screen(where: str) -> str:
    """The screen a finding names, without the number of the step."""
    numbered = STEP.fullmatch(where)
    return numbered[2] if numbered else where


def _step(steps: tuple[Step, ...], where: str) -> Step | None:
    numbered = STEP.fullmatch(where)
    if numbered:
        at = int(numbered[1]) - 1
        return steps[at] if 0 <= at < len(steps) else None
    return next((s for s in steps if s.name == where and s.picture is not None), None)


def _place(step: Step, detail: str) -> tuple[float, float, float, float] | None:
    """Where on the screen the finding is: the one control or text with the words it
    quotes. None when no words match, or several places do: a wrong mark is worse than
    none."""
    if step.screen is None or min(step.screen.size) <= 0:
        return None
    width, height = step.screen.size
    shown = in_view(step.screen)
    for quote in (next(filter(None, m)) for m in QUOTED.findall(detail)):
        said = _plain(quote)
        boxes = {e.bounds for e in shown if said and e.area > 0
                 and said in (_plain(e.desc), _plain(e.text))}
        if not boxes:
            continue
        outer = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        if any(not (outer[0] <= (b[0] + b[2]) / 2 <= outer[2]
                    and outer[1] <= (b[1] + b[3]) / 2 <= outer[3]) for b in boxes):
            return None
        x1, y1 = max(0, outer[0]), max(0, outer[1])
        x2, y2 = min(width, outer[2]), min(height, outer[3])
        return (100 * x1 / width, 100 * y1 / height,
                100 * (x2 - x1) / width, 100 * (y2 - y1) / height)
    return None


def _plain(text: str) -> str:
    return re.sub(r"\W+", " ", text or "").strip().lower()
