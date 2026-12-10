"""A scorecard: what the accessibility modules found, laid against the WCAG 2.2 rules.

WCAG 2.2 is the rule book most accessibility law points at (Section 508 and the ADA in the
United States, EN 301 549 in Europe). Each rule ("success criterion") has a number, a name
and a level: A (the minimum), AA (what laws usually ask for) and AAA.

The scorecard takes findings from any modules, each tagged with a kind ("unlabeled",
"contrast", "moves"...). Each module says which rules its kinds of finding bear on
({"contrast": ("1.4.3",)}); the scorecard knows the rules themselves, and nothing about
any module. For each rule that some module can speak to it says:

- fails: a module found something that breaks it, with how much and where. "How much"
  is how many different findings there are: one that many journeys show (the same faint
  text on a screen they all pass) is one finding, seen in that many journeys
- to look at: a module found something a person should look at, which does not by
  itself show the rule is broken (a control that may only need scrolling to, a text
  field whose edge is faint). The modules say which of their findings are which.
- no problem found: a module that covers it ran in full and found nothing
- not checked: no module that covers it ran in full; the row says how far each got

It is a pure function over plain data. It runs no check, calls no model, and knows nothing
of where the findings came from. A new module joins the scorecard by naming rules; nothing
here changes.

What it is not: a statement of conformance. A machine can show that a rule is broken; it
cannot show that a rule is met, and many rules (captions, meaningful alternatives, focus
that is not lost) are not covered at all. "No problem found" means exactly that.
"""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

FAILS, LOOK, CLEAR, UNCHECKED = "fails", "to look at", "no problem found", "not checked"
MAX_EXAMPLES = 4


@dataclass(frozen=True, slots=True)
class Criterion:
    id: str                          # "1.4.3"
    name: str
    level: str                       # A, AA, AAA
    means: str                       # in plain words


CRITERIA = (
    Criterion("1.1.1", "Non-text Content", "A",
              "every picture or icon that does something has a name"),
    Criterion("1.3.2", "Meaningful Sequence", "A",
              "the screen is read out in an order that makes sense"),
    Criterion("1.4.1", "Use of Color", "A",
              "nothing is told by colour alone"),
    Criterion("1.4.3", "Contrast (Minimum)", "AA",
              "text stands out from its background (4.5 to 1; 3 to 1 for large text)"),
    Criterion("1.4.4", "Resize Text", "AA",
              "text can grow to 200% and nothing is lost"),
    Criterion("1.4.11", "Non-text Contrast", "AA",
              "icons, outlines and the marks that show a state stand out too"),
    Criterion("2.1.1", "Keyboard", "A",
              "everything can be done with a keyboard"),
    Criterion("2.2.1", "Timing Adjustable", "A",
              "nothing important disappears before a person can read it"),
    Criterion("2.2.2", "Pause, Stop, Hide", "A",
              "what moves by itself for more than 5 seconds can be paused"),
    Criterion("2.4.6", "Headings and Labels", "AA",
              "names say what a thing is or does"),
    Criterion("2.5.1", "Pointer Gestures", "A",
              "nothing needs a swipe along a path, or more than one finger, with no other "
              "way"),
    Criterion("2.5.8", "Target Size (Minimum)", "AA",
              "controls are big enough to hit"),
    Criterion("3.3.3", "Error Suggestion", "AA",
              "an error about what was typed or chosen says how to put it right"),
    Criterion("4.1.2", "Name, Role, Value", "A",
              "a screen reader can tell what every control is, and reach what a journey needs"),
)


@dataclass(frozen=True, slots=True)
class Evidence:
    """One finding, from any module."""

    kind: str                        # "unlabeled", "contrast", "moves"...
    check: str                       # the module it came from: "reader", "colours"...
    journey: str = ""                # the journey's name
    where: str = ""                  # the screen, or the place on it
    detail: str = ""
    breaks: bool = True              # it breaks the rule; False: a place for a person to look


@dataclass(frozen=True, slots=True)
class Row:
    id: str
    name: str
    level: str
    means: str
    status: str                      # fails, to look at, no problem found, not checked
    findings: int = 0                # how many different findings, each counted once
    failing: int = 0                 # how many of them break the rule (the rest: to look at)
    journeys: int = 0                # how many journeys they show up in
    examples: list[str] = field(default_factory=list)
    covered_by: tuple[str, ...] = ()
    why: str = ""                    # on a "not checked" row whose modules ran in part:
    #                                  how far each got ("motion: 41 of 42 journeys")

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "covered_by": list(self.covered_by)}


@dataclass(frozen=True, slots=True)
class Scorecard:
    rows: list[Row]
    checks_run: tuple[str, ...]      # every module that ran at all
    partly: Mapping[str, str] = field(default_factory=dict)   # of those: not in full

    @property
    def counts(self) -> dict[str, int]:
        return {status: sum(1 for r in self.rows if r.status == status)
                for status in (FAILS, LOOK, CLEAR, UNCHECKED)}

    def to_dict(self) -> dict[str, Any]:
        return {"rows": [r.to_dict() for r in self.rows], "counts": self.counts,
                "checks_run": list(self.checks_run), "partly": dict(self.partly),
                "note": f"Evidence on {len(self.rows)} WCAG 2.2 rules, not a claim of "
                        "conformance: \"fails\" means a finding that breaks the rule, "
                        "\"to look at\" one that a person should judge, and no finding "
                        "does not show a rule is met. Many rules need a person to judge "
                        "and are not covered."}


Rules = Mapping[str, Mapping[str, tuple[str, ...]]]


def build(evidence: list[Evidence], rules: Rules, ran: set[str] | frozenset[str],
          partly: Mapping[str, str] | None = None) -> Scorecard:
    """Lay `evidence` against the rules. `rules`: for each module, the rules each of its
    kinds of finding bears on ({"colours": {"contrast": ("1.4.3",)}}). `ran`: the modules
    that ran in full, which is what tells "no problem found" from "not checked".
    `partly`: the modules that ran, but not in full, each with how far it got in a few
    words ("41 of 42 journeys"). What they found counts; their rules stay "not checked",
    and the row says why."""
    partly = dict(partly or {})
    rows = []
    for c in CRITERIA:
        covers = tuple(sorted(module for module, kinds in rules.items()
                              if any(c.id in ids for ids in kinds.values())))
        if not covers:
            continue                 # no module speaks to this rule: it is not on the card
        against = [e for e in evidence if c.id in rules.get(e.check, {}).get(e.kind, ())]
        status = (FAILS if any(e.breaks for e in against) else LOOK if against
                  else CLEAR if any(m in ran for m in covers) else UNCHECKED)
        # the findings that break the rule are shown first: they are why it "fails"
        ordered = sorted(against, key=lambda e: not e.breaks)
        examples = list(dict.fromkeys(_example(e) for e in ordered))[:MAX_EXAMPLES]
        # a module that ran in part says how far it got; "" when none of them ran at all
        why = "; ".join(f"{m}: {partly.get(m, 'not run')}" for m in covers) \
            if status == UNCHECKED and any(m in partly for m in covers) else ""
        rows.append(Row(id=c.id, name=c.name, level=c.level, means=c.means, status=status,
                        # not by `where`: it is the walk's own name for the screen, free
                        # text, so one button on one screen would count once per wording
                        findings=len({(e.check, e.kind, e.detail) for e in against}),
                        failing=len({(e.check, e.kind, e.detail) for e in against
                                     if e.breaks}),
                        journeys=len({e.journey for e in against if e.journey}),
                        examples=examples, covered_by=covers, why=why))
    return Scorecard(rows=rows, checks_run=tuple(sorted({*ran, *partly})), partly=partly)


def markdown(card: Scorecard, title: str = "Accessibility scorecard") -> str:
    """The scorecard as a table to paste into a report."""
    counts = card.counts
    lines = [f"# {title}", "",
             f"{counts[FAILS]} rules with evidence against them, {counts[LOOK]} with "
             f"something to look at, {counts[CLEAR]} with no problem found, "
             f"{counts[UNCHECKED]} not checked. Checks run: "
             f"{', '.join(_ran(m, card.partly) for m in card.checks_run) or 'none'}.", "",
             "| WCAG 2.2 | Level | In plain words | Result | Findings | Journeys | Example |",
             "|---|---|---|---|---|---|---|"]
    for r in card.rows:
        example = _cell(r.examples[0]) if r.examples else ""
        status = f"{r.status} ({_cell(r.why)})" if r.why else r.status
        lines.append(f"| {r.id} {_cell(r.name)} | {r.level} | {_cell(r.means)} | {status} | "
                     f"{_found(r)} | {r.journeys or ''} | {example} |")
    lines += ["", f"_{card.to_dict()['note']}_"]
    return "\n".join(lines)


def _ran(module: str, partly: Mapping[str, str]) -> str:
    """A module in the "Checks run" line: one that did not run in full says how far."""
    return f"{module} ({partly[module]})" if module in partly else module


def _cell(text: str) -> str:
    """Text that stays in its table cell: on one line, with no "|" to end the cell."""
    return " ".join(text.split()).replace("|", "/")


def _found(r: Row) -> str:
    """The findings on a row: on a failing row, how many of them fail, when not all do."""
    if r.status == FAILS and r.failing < r.findings:
        return f"{r.failing} fail, {r.findings - r.failing} to look at"
    return str(r.findings or "")


def _example(e: Evidence) -> str:
    place = " · ".join(p for p in (e.journey, e.where) if p)
    return f"{place}: {e.detail}"[:220] if place else e.detail[:220]
