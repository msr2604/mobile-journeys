# builder

Runs the modules you pick on the journeys you pick, and files what each one says.

| Item | What |
|---|---|
| **Takes in** | the journey list, the picks (a module and the walk it judges), every module's rules, the tools a module may use, and optionally a `Walker` to make a missing walk |
| **Gives back** | `results.json`: each module's result per journey, the run it was judged on, and the scorecard; for each result, whether it is out of date |
| **Uses a model** | not itself; a picked module may |
| **Depends on** | the kernel (`book`, `errors`, `workspace`), `explore` (to read saved walks), `imaging`, `module`, `platform`, `record`, `scorecard`, `screen` |

## Use it alone

```bash
journey build wikipedia --with reader,colours:dark     # walks what is missing first
journey scorecard wikipedia
```

```python
from journey import builder
from a11y_lens import modules

results = builder.build(space, book, modules.picks("colours"), rules, tools)
builder.mark_judged_on(space, results)                 # marks results judged on an older walk
print(builder.out_of_date_line(results, "wikipedia"))  # "" when none are
```

It knows no module: it calls each pick's `judge` and stores the result. A result is
judged again only when its walk or the module's `version` changed (`rejudge=True`: all).
Without a `Walker`, a missing walk means "not checked". More:
[Modules and the builder](../../../docs/architecture-modules.md).

## Inside

| File | Job |
|---|---|
| `judging.py` | the build: make what is missing, judge, file |
| `plan.py` | which walks are needed, and which must be made |
| `saved.py` | which saved walk a module judges |
| `steps.py` | a saved walk as a module's input |
| `runs.py` | reading a run's files |
| `results.py` | the results file, one build at a time, and which results are out of date |
| `findings.py` | the findings laid out for the scorecard |
