# coverage

How much of the app did the walk reach? Measured from the phone against the source map,
never by the model.

| Item | What |
|---|---|
| **Takes in** | the source map, and for each step of each walk, which code screens were showing |
| **Gives back** | in-scope screens reached and paths taken, out of all the code has; which walked journeys a code change can touch |
| **Uses a model** | no |
| **Depends on** | the source map and how words are compared (`source`), and the screen types (`screen`) |

## Use it alone

```bash
journey report wikipedia        # rebuilds coverage and the report of the latest run
journey affected wikipedia --diff v1..v2   # which walked journeys a change can touch
```

```python
from journey.coverage import measure, measure_walks, seen_from_steps

coverage = measure(source, seen_from_steps(steps))    # steps: a run's steps.jsonl rows
together = measure_walks(source, [seen_from_steps(a), seen_from_steps(b)])
print(together.to_dict())                             # "walks": 2
```

## How a screen is seen

- At each step the phone says which of the app's screens are in front. The model never
  sees this, so it cannot aim at the number.
- Android names the activity in front, but not a screen drawn inside it (a Compose
  destination, a Flutter route). Such a screen is seen by words only it draws. Those are
  listed apart (`reached_by_text`).
- Word matching is strict (`text.py`, `WordReader`): case counts.
- The app's coverage is all walks of its list on the last app version walked.

Details: [Coverage](../../../docs/COVERAGE.md).

## Inside

| File | Job |
|---|---|
| `measure.py` | the measure |
| `text.py` | telling a screen the phone does not name by its own words |
| `affected.py` | which walked journeys a change can touch |
