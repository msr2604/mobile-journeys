# scorecard

Findings laid against the WCAG 2.2 rules.

| Item | What |
|---|---|
| **Takes in** | findings from any modules, each tagged with a kind; and, per module, the rules each kind bears on |
| **Gives back** | for each rule: fails (a finding that breaks it, with how many different findings, in how many journeys, and where), to look at (only findings a person should judge), no problem found, or not checked |
| **Uses a model** | no |
| **Depends on** | nothing else in journey |

## Use it alone

```bash
journey scorecard wikipedia                 # the table; --json, --save card.md
```

```python
from journey.scorecard import Evidence, build, markdown

rules = {"mine": {"faint_text": ("1.4.3",)}}          # what my findings bear on
card = build([Evidence("faint_text", "mine", "Sign up", "Home", "grey on grey")],
             rules, ran={"mine"})
print(markdown(card))
```

A module joins the scorecard by naming rules; nothing here changes. What it is not: a
statement of conformance. A machine can show that a rule is broken, never that it is met,
so the best a rule gets is "no problem found".

## Inside

`card.py` the rules and the table
