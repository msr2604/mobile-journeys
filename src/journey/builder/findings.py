"""Every module's findings, laid against the WCAG 2.2 rules (journey.scorecard).

The scorecard knows no module and no results file: it is handed plain evidence. This is
the glue that reads the evidence out of `results.json`.
"""

from collections.abc import Collection, Mapping
from typing import Any

from a11y_lens.module import BLOCKS, HINT, MODEL_FAILED, SERIOUS, UNKNOWN

from journey.scorecard import Evidence, Scorecard
from journey.scorecard import build as lay_out

Rules = Mapping[str, Mapping[str, tuple[str, ...]]]


def scorecard(results: dict[str, Any], rules: Rules,
              journeys: Collection[str] | None = None) -> Scorecard:
    """Every finding in `results`, laid against the WCAG 2.2 rules.

    `journeys`: the ids of the journeys that count (walked and in scope: those the list
    has as completed, `results.counting`). Results of any other journey are left out.
    Without it, every journey that has an entry counts.

    A module ran in full (so that no finding from it reads "no problem found") only when
    it judged every one of those journeys, and the model answered for every screen it was
    asked about. A journey no build has reached holds it back like any other. A module
    that judged only some of them, or where the model failed, leaves its rules "not
    checked", and the card says how far it got: what it did find still counts."""
    evidence: list[Evidence] = []
    judged: dict[str, set[str]] = {}             # module -> journeys it gave a verdict on
    short: dict[str, set[str]] = {}              # module -> journeys not judged in full
    entries = results.get("journeys", {})
    count = set(entries) if journeys is None else set(journeys)
    for journey_id, entry in entries.items():
        if journey_id not in count:
            continue
        for key, found in entry.get("results", {}).items():
            if not isinstance(found, dict) or not found.get("module"):
                continue                         # not a result at all
            module, unknown = found["module"], found.get("verdict") == UNKNOWN
            if module in rules:                  # one that names no rule (a check of
                if not unknown:                  # translation) is not one of the card's
                    judged.setdefault(module, set()).add(journey_id)
                if unknown or (found.get("facts") or {}).get(MODEL_FAILED):
                    short.setdefault(module, set()).add(journey_id)
            if not unknown:
                evidence += _evidence(entry.get("name", ""), key.partition(":")[2], found)
    full = {m: seen - short.get(m, set()) for m, seen in judged.items()}
    ran = {m for m, seen in full.items() if seen >= count}
    partly = {m: f"{len(seen)} of {len(count)} journeys"
              for m, seen in full.items() if m not in ran}
    return lay_out(evidence, rules, ran, partly)


def _evidence(journey: str, variant: str, found: dict[str, Any]) -> list[Evidence]:
    """One result's findings, each as a piece of evidence. A hint is not evidence."""
    return [Evidence(kind=f["kind"], check=found["module"], journey=journey,
                     where=" · ".join(x for x in (variant, f.get("where")) if x),
                     detail=f.get("detail", ""),
                     # as a module's own verdict goes: serious or worse fails
                     breaks=f.get("severity", SERIOUS) in (BLOCKS, SERIOUS))
            for f in found.get("findings", [])
            if isinstance(f, dict) and f.get("kind") and f.get("severity") != HINT]
