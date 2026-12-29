"""WCAG 2.1 A and AA report: all 50 rules, what was found, and what a person must check.

- `lay_out(problems, rules, ran, partly)`: each rule with the problems that bear on it
- `question`, `groups_of`, `merged` (`merge.py`): the same problem on many screens told once;
  the caller asks the model, and its answer can only put findings together and name them
- `html(report)`, `markdown(report)`, `Report.to_dict()`: the report to hand to someone

Depends on: nothing else in journey.
"""

from journey.wcag21.criteria import WCAG21_AA, Criterion
from journey.wcag21.merge import (
    SCHEMA,
    SYSTEM,
    Group,
    fits,
    groups_of,
    key,
    merged,
    question,
    reported,
    worth_asking,
)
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
    Rules,
    html,
    lay_out,
    markdown,
    with_pictures,
)

__all__ = ["BY_HAND", "CLEAR", "LOOK", "PROBLEM", "SCHEMA", "SHOWN", "SYSTEM", "WCAG21_AA",
           "Criterion", "Group", "Picture", "Problem", "Report", "Row", "Rules", "fits",
           "groups_of", "html", "key", "lay_out", "markdown", "merged", "question", "reported",
           "with_pictures", "worth_asking"]
