# wcag21

The report on the 50 rules of WCAG 2.1 Level A and AA, for people who fix apps.

| Item | What |
|---|---|
| **Takes in** | problems from any checks, and the rules each kind of problem bears on |
| **Gives back** | for each of the 50 rules: problem found, needs a look, no problem found, or check by hand, with pictures and a step to try on the phone |
| **Uses a model** | no. `merge.py` writes the question that puts repeats together and reads the answer; the caller asks it |
| **Depends on** | nothing else in journey |

## Use it alone

```bash
journey wcag wikipedia                       # writes one HTML file with its pictures inside
journey wcag wikipedia --platform ios --save report.html    # .html, .md or .json
```

It works the same for native, Compose, SwiftUI, React Native and Flutter apps: it reads what
the checks found on the phone, not the code. It says where a check is less sure of a toolkit.

It never says an app complies. A machine can show a rule is broken, not that it is met.

## Inside

`criteria.py` the 50 rules and how a person checks each · `report.py` the report · `merge.py` the same
problem on many screens told once
