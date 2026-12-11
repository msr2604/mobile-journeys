# Telemetry

journey keeps a small record of its own use: which commands ran, how they ended, and what
a walk came to, in numbers. By default it stays on your computer. Nothing is sent.

```
$ journey share
level: local (one of off, local, 1, 2; JOURNEY_TELEMETRY sets it)
sent to: nothing is sent
```

## 🎚️ The levels

| `JOURNEY_TELEMETRY` | Kept in the workspace | Sent |
|---|---|---|
| `off` | nothing | nothing |
| `local` (default) | every event | nothing |
| `1` | every event | `command` and `error` events |
| `2` | every event | level 1, plus `run_summary`, `score`, `reader_gap`, `benchmark` |

Nothing is sent unless the level is `1` or `2` **and** you set `JOURNEY_OTEL_ENDPOINT`.
journey has no address of its own.

## 📦 What an event holds

| Kind | Body |
|---|---|
| `command` | the command, the **names** of its flags, exit code, a duration bucket, Python version, OS |
| `error` | the error's type and where in journey it was raised; never its message |
| `run_summary` | app, platform, toolkit, how the walk ended, model, moves, cost, time, journeys by status |
| `score` | precision, recall, second-look agreement |
| `reader_gap` | how many places the source reader could not read |
| `benchmark` | `make bench`'s numbers |

Each event also has `install`: a random id for this workspace. **Apps are named only if
built in.** Any other app is a hash, made with a secret that is never sent.

## 🚫 Never recorded, never sent

- screenshots, screen text, what the model thought, what was tapped or typed
- journey names, goals, quotes, web addresses
- your own app ids, device serials, paths, flag values, error messages

`telemetry/redact.py` builds every body from a fixed list of allowed fields and drops the
rest. A test checks it.

## 👀 Look before you send

```bash
journey usage                        # totals of what was recorded here
journey share --preview              # what would be sent of the last 10 events
journey share --preview --level 2    # the same, at level 2
journey share --preview --last 3     # the last 3 events only
```

The local record is a plain file you can read or delete: `workspace/telemetry/events.jsonl`.

## 📈 Metrics

Events go out as OpenTelemetry log records. A few numbers are also metrics:
`journey.commands`, and per walk `journey.run.moves`, `journey.run.cost` and
`journey.run.duration`. Set it up: [Sending telemetry](telemetry-sending.md).
