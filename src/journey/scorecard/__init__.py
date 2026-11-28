"""Scorecard: accessibility findings laid against the WCAG 2.2 rules.

- `build(evidence, rules, ran)`: for each rule some module speaks to: fails (with how much
  evidence and where), no problem found, or not checked. `rules` is what each module says
  its kinds of finding bear on; the scorecard itself knows the rules and no module
- `markdown(card)`: the same as a table for a report

Input is plain findings, each tagged with a kind and the module it came from. It runs no
check and calls no model, so it works with findings from anywhere.

Depends on: nothing else in journey.
"""

from journey.scorecard.card import CRITERIA, Criterion, Evidence, Row, Scorecard, build, markdown

__all__ = ["CRITERIA", "Criterion", "Evidence", "Row", "Scorecard", "build", "markdown"]
