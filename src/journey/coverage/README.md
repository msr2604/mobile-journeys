# coverage

How much of the app did the walk reach? Measured by the phone against the source map,
never by the model.

| Item | What |
|---|---|
| **Takes in** | the source map, and for every step of each walk, which code screens were showing |
| **Gives back** | in-scope screens reached and paths taken, out of all the code has |
| **Uses a model** | no |
| **Depends on** | the source map and how words are compared (`source`), and the screen types (`screen.py`) to read a saved screen |

## Use it alone

```bash
journey report wikipedia        # rebuilds coverage and the report of the latest run
```

The app's coverage is all its walks together: every walk of its journey list on the app
version walked last, even one that stopped early (not the walks made for modules or the
second pass). A screen or path any of them reached counts once. One run opened by name
shows its own.

```python
from journey.coverage import measure, measure_walks, seen_from_steps

coverage = measure(source, seen_from_steps(steps))    # steps: a run's steps.jsonl rows
together = measure_walks(source, [seen_from_steps(a), seen_from_steps(b)])   # two walks
print(together.to_dict())                             # "walks": 2
```

At each step the phone itself says which of the app's screens are in front (a "referee"
reading, taken with the screenshot). The model never sees those readings or the source
map, so it cannot aim at the number. Android names the activity in front but not a screen
a toolkit draws inside it (a Compose destination, a Flutter route); such a screen is seen
by its own words instead: words only it draws (listed in the source map by its toolkit's
reader) on the saved screen, read with the screen types. Screens seen that way are listed
apart (`reached_by_text`). Details: [Coverage](../../../docs/COVERAGE.md).

Text from a server can repeat an app's own words, so the comparison is strict (`text.py`,
`WordReader`, one for each walk):

- words match with their case; only runs of spaces do not count
- at one step, a screen seen by a single word gives way when another screen is seen by
  more words, and that word is not trusted again for its screen in the rest of the walk
- the app's start screen (often the frame around the others, a tab bar) neither gives way
  nor makes another give way

```python
from journey.coverage import WordReader

words = WordReader(source)               # one for each walk: it remembers what it distrusts
words.seen({"My compatibility", "Matches", "Food processing level"})   # -> ("Product",)
```

## Which journeys a change can touch

The same records read backwards (`journey affected APP`): changed files to the screens the
source map says they define, and those screens to the journeys whose steps showed them.
A file that defines no known screen is listed, never dropped.

```python
from journey.coverage import affected, screens_by_journey, seen_from_steps

walked = screens_by_journey(steps, seen_from_steps(steps, source, run_root))  # one walk
found = affected(source, ["app/src/main/java/org/x/SearchActivity.kt"], walked)
found.journeys      # {"search": ["SearchActivity"]}
found.unmatched     # changed files that define no known screen
```

## Inside

`measure.py` the measure · `text.py` telling a screen the phone does not name by its own
words · `affected.py` which walked journeys a change can touch
