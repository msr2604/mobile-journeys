# builder

Runs the modules a person picked on the journeys they picked, and files what each says.

| Item | What |
|---|---|
| **Takes in** | the journey list, the picks (a module and the walk it judges), every module's rules, the tools a module may use, and optionally a `Walker` that makes a walk that is missing |
| **Gives back** | `results.json`: each module's result for each journey, with the run it was judged on, and the scorecard worked out from them; for each result, whether its walk is still the one to judge |
| **Uses a model** | not itself: a picked module may |
| **Depends on** | the kernel (`book`, `errors`, `workspace`), `explore` (to read what a walk saved), `imaging`, `module.py`, `platform`, `scorecard`, `screen.py` |

## Use it alone

```bash
journey build wikipedia --with reader,colours:dark     # walks what is missing first
journey scorecard wikipedia
```

```python
from journey import builder
from a11y_lens import modules

results = builder.build(space, book, modules.picks("colours"), rules, tools)
stale = builder.mark_judged_on(space, results)       # judged on an older walk (and only
print(builder.out_of_date_line(results, "wikipedia"))  # completed journeys' results kept)
```

The builder knows no module: it is handed picks, calls each one's `judge`, and stores what
comes back. A walk is made once and judged as often as wanted. A result is judged again
only when something it was judged on changed (the walk's run, the light walk it was
compared with, the module's `version`) or it said "not checked"; `rejudge=True` judges
every one again. Without a `Walker`, a
module whose walk is missing says "not checked". Walks made for modules live under
`walks/<walk>/`, on a scratch copy of the journey list, so the real list is never touched.

## Inside

`judging.py` the build: make what is missing, judge, file · `plan.py` which walks are
needed and which must be made · `saved.py` which saved walk a module judges ·
`steps.py` a saved walk as a module's input · `runs.py` reading a run's files ·
`results.py` the results file, one build at a time, and which results are out of date ·
`findings.py` the findings laid out for the scorecard
