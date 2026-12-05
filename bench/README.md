# bench

A fixed, offline benchmark: numbers a change to journey can be compared against without
walking an app or asking a model.

```bash
make bench                       # = journey bench --out bench/results.json
```

It reads the workspace (`JOURNEY_HOME`) and changes nothing in it:

| What | From | Kept in `results.json` |
|---|---|---|
| Source counts | each built-in app's saved `source.json`, both platforms | screens, paths, in scope, sign-in, internal, unlinked, behind a safety limit, not told apart |
| Answer keys | each built-in app's `answer_key.json` with its journey list (`journey.score`) | precision, recall and second-look agreement against one rater's key (see docs/HOW_IT_WORKS.md for what that does and does not show) |

Your own apps (`apps.toml`) are never read. Nothing is cloned: an app without a saved
source map is left out. The same numbers are recorded as a `benchmark` event at your
telemetry level ([docs/TELEMETRY.md](../docs/TELEMETRY.md)).

`results.json` is kept in the repository, so a change that moves a number shows in its
diff. A count that changes needs a reason written in the pull request.
