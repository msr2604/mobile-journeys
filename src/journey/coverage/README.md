# coverage

How much of the app did the walk reach? Measured by the phone against the source map,
never by the model.

| | |
|---|---|
| **Takes in** | the source map, and for every step of a walk, which code screens were showing |
| **Gives back** | in-scope screens reached and paths taken, out of all the code has |
| **Uses a model** | no |
| **Depends on** | the source map (`source`) only |

## Use it alone

```bash
journey report wikipedia        # rebuilds coverage and the report of the latest run
```

```python
from journey.coverage import measure, seen_from_steps

coverage = measure(source, seen_from_steps(steps))    # steps: a run's steps.jsonl rows
print(coverage.to_dict())
```

At each step the phone itself says which of the app's screens are in front (a "referee"
reading, taken with the screenshot). The model never sees those readings or the source
map, so it cannot aim at the number. Android names the activity in front but not the
Compose destination inside it; that one is seen by its text instead: words only it draws
(listed in the source map) on the saved screen. Screens seen that way are listed apart
(`reached_by_text`). Details: [Coverage](../../../docs/COVERAGE.md).

## Inside

`measure.py` the measure · `text.py` telling a Compose destination by its words
