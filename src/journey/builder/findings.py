"""Every module's findings, laid against the WCAG 2.2 rules (journey.scorecard).

The scorecard knows no module and no results file: it is handed plain evidence. This is
the glue that reads the evidence out of `results.json`.
"""

from collections.abc import Mapping
from typing import Any

from a11y_lens.module import BLOCKS, HINT, SERIOUS, UNKNOWN

from journey.scorecard import Evidence, Scorecard
from journey.scorecard import build as lay_out

Rules = Mapping[str, Mapping[str, tuple[str, ...]]]


def scorecard(results: dict[str, Any], rules: Rules) -> Scorecard:
    """Every finding in `results`, laid against the WCAG 2.2 rules."""
    evidence: list[Evidence] = []
    ran: set[str] = set()
    for entry in results.get("journeys", {}).values():
        for key, found in entry.get("results", {}).items():
            if not isinstance(found, dict) or found.get("verdict") == UNKNOWN \
                    or not found.get("module"):
                continue                         # not judged, or not a result at all
            if found["module"] in rules:         # a module that names no rule (a check
                ran.add(found["module"])         # of translation) is not one of the card's
            evidence += _evidence(entry.get("name", ""), key.partition(":")[2], found)
    return lay_out(evidence, rules, ran)


def _evidence(journey: str, variant: str, found: dict[str, Any]) -> list[Evidence]:
    """One result's findings, each as a piece of evidence. A hint is not evidence."""
    return [Evidence(kind=f["kind"], check=found["module"], journey=journey,
                     where=" · ".join(x for x in (variant, f.get("where")) if x),
                     detail=f.get("detail", ""),
                     # as a module's own verdict goes: serious or worse fails
                     breaks=f.get("severity", SERIOUS) in (BLOCKS, SERIOUS))
            for f in found.get("findings", [])
            if isinstance(f, dict) and f.get("kind") and f.get("severity") != HINT]
