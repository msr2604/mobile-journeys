"""A scorecard: what the accessibility checks found, laid against the WCAG 2.2 rules.

WCAG 2.2 is the rule book most accessibility law points at (Section 508 and the ADA in the
United States, EN 301 549 in Europe). Each rule ("success criterion") has a number, a name
and a level: A (the minimum), AA (what laws usually ask for) and AAA.

The scorecard takes findings from any checks, each tagged with a kind ("unlabeled",
"contrast", "moves"...), and says for each rule the checks can speak to:

- fails: there is evidence against it, with how much and where
- no problem found: the checks that cover it ran and found nothing
- not checked: none of the checks that cover it ran

It is a pure function over plain data. It runs no check, calls no model, and knows nothing
of where the findings came from.

What it is not: a statement of conformance. A machine can show that a rule is broken; it
cannot show that a rule is met, and many rules (captions, meaningful alternatives, focus
that is not lost) are not covered at all. "No problem found" means exactly that.
"""

from dataclasses import asdict, dataclass, field
from typing import Any

FAILS, CLEAR, UNCHECKED = "fails", "no problem found", "not checked"
MAX_EXAMPLES = 4


@dataclass(frozen=True, slots=True)
class Criterion:
    id: str                          # "1.4.3"
    name: str
    level: str                       # A, AA, AAA
    means: str                       # in plain words
    kinds: tuple[str, ...]           # the kinds of finding that count against it
    checks: tuple[str, ...]          # the checks that cover it


CRITERIA = (
    Criterion("1.1.1", "Non-text Content", "A",
              "every picture or icon that does something has a name",
              ("unlabeled",), ("reader", "blind")),
    Criterion("1.3.2", "Meaningful Sequence", "A",
              "the screen is read out in an order that makes sense",
              ("order_jump",), ("reader",)),
    Criterion("1.4.1", "Use of Color", "A",
              "nothing is told by colour alone",
              ("colour_only", "states_look_alike"), ("colours", "dark", "high_contrast")),
    Criterion("1.4.3", "Contrast (Minimum)", "AA",
              "text stands out from its background (4.5 to 1; 3 to 1 for large text)",
              ("contrast", "text_over_picture"), ("colours", "dark", "high_contrast")),
    Criterion("1.4.4", "Resize Text", "AA",
              "text can grow to 200% and nothing is lost",
              ("cut_off", "clipped", "overlap", "out_of_reach", "did_not_grow", "off_screen",
               "large_text_stuck"), ("large_text",)),
    Criterion("1.4.11", "Non-text Contrast", "AA",
              "icons, outlines and the marks that show a state stand out too",
              ("low_contrast", "vanishes"), ("colours", "dark", "high_contrast")),
    Criterion("2.1.1", "Keyboard", "A",
              "everything can be done with a keyboard or a switch",
              ("unreachable",), ("keys",)),
    Criterion("2.2.1", "Timing Adjustable", "A",
              "nothing important disappears before a person can read it",
              ("vanishing_message",), ("motion",)),
    Criterion("2.2.2", "Pause, Stop, Hide", "A",
              "what moves by itself for more than 5 seconds can be paused",
              ("moves",), ("motion",)),
    Criterion("2.4.3", "Focus Order", "A",
              "moving through the screen follows its layout",
              ("order_jump",), ("reader",)),
    Criterion("2.4.6", "Headings and Labels", "AA",
              "names say what a thing is or does",
              ("vague_label", "same_label", "unclear_action", "misled"),
              ("reader", "words")),
    Criterion("2.5.1", "Pointer Gestures", "A",
              "nothing needs a long press, a drag or a swipe with no other way",
              ("gesture",), ("keys",)),
    Criterion("2.5.8", "Target Size (Minimum)", "AA",
              "controls are big enough to hit",
              ("small_target",), ("reader",)),
    Criterion("3.1.5", "Reading Level", "AAA",
              "the app's own words can be read without advanced schooling",
              ("jargon", "abbreviation", "long_sentence"), ("words",)),
    Criterion("3.2.4", "Consistent Identification", "AA",
              "the same thing has the same name everywhere",
              ("two_names",), ("words",)),
    Criterion("3.3.1", "Error Identification", "A",
              "an error says what went wrong",
              ("unclear_error",), ("words",)),
    Criterion("4.1.2", "Name, Role, Value", "A",
              "a screen reader can tell what every control is, and reach what a journey needs",
              ("unlabeled", "lost", "blind_stuck"), ("reader", "blind")),
    Criterion("4.1.3", "Status Messages", "AA",
              "a message that appears is there long enough to be noticed",
              ("vanishing_message",), ("motion",)),
)


@dataclass(frozen=True, slots=True)
class Evidence:
    """One finding, from any check."""

    kind: str                        # "unlabeled", "contrast", "moves"...
    check: str                       # the check it came from: "reader", "colours"...
    journey: str = ""                # the journey's name
    where: str = ""                  # the screen, or the place on it
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Row:
    id: str
    name: str
    level: str
    means: str
    status: str                      # fails, no problem found, not checked
    findings: int = 0
    journeys: int = 0                # how many journeys it shows up in
    examples: list[str] = field(default_factory=list)
    covered_by: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "covered_by": list(self.covered_by)}


@dataclass(frozen=True, slots=True)
class Scorecard:
    rows: list[Row]
    checks_run: tuple[str, ...]

    @property
    def counts(self) -> dict[str, int]:
        return {status: sum(1 for r in self.rows if r.status == status)
                for status in (FAILS, CLEAR, UNCHECKED)}

    def to_dict(self) -> dict[str, Any]:
        return {"rows": [r.to_dict() for r in self.rows], "counts": self.counts,
                "checks_run": list(self.checks_run),
                "note": "Evidence against a rule, not a claim that any rule is met. Many "
                        "rules need a person to judge and are not covered."}


def build(evidence: list[Evidence], checks_run: set[str] | frozenset[str]) -> Scorecard:
    """Lay `evidence` against the rules. `checks_run`: the checks that were run at all,
    which is what tells "no problem found" from "not checked"."""
    rows = []
    for c in CRITERIA:
        against = [e for e in evidence if e.kind in c.kinds]
        ran = tuple(check for check in c.checks if check in checks_run)
        status = FAILS if against else CLEAR if ran else UNCHECKED
        examples = list(dict.fromkeys(_example(e) for e in against))[:MAX_EXAMPLES]
        rows.append(Row(id=c.id, name=c.name, level=c.level, means=c.means, status=status,
                        findings=len(against),
                        journeys=len({e.journey for e in against if e.journey}),
                        examples=examples, covered_by=c.checks))
    return Scorecard(rows=rows, checks_run=tuple(sorted(checks_run)))


def markdown(card: Scorecard, title: str = "Accessibility scorecard") -> str:
    """The scorecard as a table to paste into a report."""
    counts = card.counts
    lines = [f"# {title}", "",
             f"{counts[FAILS]} rules with evidence against them, {counts[CLEAR]} with no "
             f"problem found, {counts[UNCHECKED]} not checked. Checks run: "
             f"{', '.join(card.checks_run) or 'none'}.", "",
             "| WCAG 2.2 | Level | In plain words | Result | Findings | Journeys | Example |",
             "|---|---|---|---|---|---|---|"]
    for r in card.rows:
        example = r.examples[0].replace("|", "/") if r.examples else ""
        lines.append(f"| {r.id} {r.name} | {r.level} | {r.means} | {r.status} | "
                     f"{r.findings or ''} | {r.journeys or ''} | {example} |")
    lines += ["", f"_{card.to_dict()['note']}_"]
    return "\n".join(lines)


def _example(e: Evidence) -> str:
    place = " · ".join(p for p in (e.journey, e.where) if p)
    return f"{place}: {e.detail}"[:220] if place else e.detail[:220]
