"""WCAG 2.1 A and AA report: all 50 rules, what was found, and what a person must check.

- `lay_out(problems, rules, ran, partly)`: each rule with the problems that bear on it
- `html(report)`, `markdown(report)`, `Report.to_dict()`: the report to hand to someone

Depends on: nothing else in journey.
"""

from journey.wcag21.criteria import WCAG21_AA, Criterion
from journey.wcag21.report import (
    BY_HAND,
    CLEAR,
    LOOK,
    PROBLEM,
    SHOWN,
    Picture,
    Problem,
    Report,
    Row,
    html,
    lay_out,
    markdown,
    with_pictures,
)

__all__ = ["BY_HAND", "CLEAR", "LOOK", "PROBLEM", "SHOWN", "WCAG21_AA", "Criterion", "Picture",
           "Problem", "Report", "Row", "html", "lay_out", "markdown", "with_pictures"]
