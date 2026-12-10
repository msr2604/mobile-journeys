"""Every module's findings, laid against the WCAG 2.2 rules (journey.scorecard).

The scorecard knows no module and no results file: it is handed plain evidence. This is
the glue that reads the evidence out of `results.json`.
"""

from collections.abc import Mapping
from typing import Any

from a11y_lens.module import BLOCKS, HINT, MODEL_FAILED, SERIOUS, UNKNOWN

from journey.scorecard import Evidence, Scorecard
from journey.scorecard import build as lay_out

Rules = Mapping[str, Mapping[str, tuple[str, ...]]]


def scorecard(results: dict[str, Any], rules: Rules) -> Scorecard:
    """Every finding in `results`, laid against the WCAG 2.2 rules.

    A module counts as run (so that no finding from it reads "no problem found") only when
    it judged every journey, and the model answered for every screen it was asked about.
    A module that ran on some journeys, or where the model failed, leaves its rules "not
    checked": what it did find still counts."""
    evidence: list[Evidence] = []
    judged: dict[str, set[str]] = {}             # module -> journeys judged in full
    partly: set[str] = set()                     # modules not judged in full somewhere
    journeys = results.get("journeys", {})
    for journey_id, entry in journeys.items():
        for key, found in entry.get("results", {}).items():
            if not isinstance(found, dict) or not found.get("module"):
                continue                         # not a result at all
            module = found["module"]
            if found.get("verdict") == UNKNOWN or (found.get("facts") or {}).get(MODEL_FAILED):
                partly.add(module)
            elif module in rules:                # a module that names no rule (a check of
                judged.setdefault(module, set()).add(journey_id)  # translation): not the card's
            if found.get("verdict") != UNKNOWN:
                evidence += _evidence(entry.get("name", ""), key.partition(":")[2], found)
    ran = {m for m, seen in judged.items() if len(seen) >= len(journeys) and m not in partly}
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
