# bench

A fixed, offline benchmark. It gives numbers a change to journey can be compared against,
with no walk and no model.

```bash
make bench                       # = journey bench --out bench/results.json
```

## 📥 Input → 📤 Output

| | |
|---|---|
| **Reads** | the workspace (`JOURNEY_HOME`): each built-in app's saved `source.json` and `answer_key.json` |
| **Writes** | `bench/results.json` |
| **Needs** | nothing else: nothing is walked, cloned or asked of a model |

| What | Kept in `results.json` |
|---|---|
| Source counts | screens, paths, in scope, sign-in, internal, unlinked, behind a safety limit, not told apart |
| Answer keys | precision, recall and second-look agreement against one person's key ([Self-checks](../docs/self-checks.md)). A key that says yes to everything tests nothing, and is left out: today that is all of them |

Your own apps are never read. An app without a saved source map is left out. The same
numbers are recorded as a `benchmark` event ([Telemetry](../docs/TELEMETRY.md)).

`results.json` is kept in the repository, so a change that moves a number shows in its
diff. Say why in the pull request.
