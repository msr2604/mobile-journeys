# telemetry

What journey records about its own use. It is kept in the workspace, and sent only if you
set an OpenTelemetry endpoint. Details: [Telemetry](../../../docs/TELEMETRY.md).

| Item | What |
|---|---|
| **Takes in** | plain facts the program hands it: a command's name, flag names, exit code and time; a walk's counts; score numbers |
| **Gives back** | versioned events, one line each in `<workspace>/telemetry/events.jsonl`; the same events as OTLP/HTTP JSON |
| **Uses a model** | no |
| **Depends on** | `workspace` (where the file lives), and the standard library |

It never reads a journey list, a step log, a lesson or a score itself. `cli.py` and
`pipeline.py` hand it the facts.

## Use it alone

```python
from journey import telemetry
from journey.workspace import Workspace

agreed = telemetry.Consent("2", "http://127.0.0.1:4318")   # level, your collector
event = telemetry.Command("apps", ("--json",), 0, "<1s")
kept = telemetry.record(Workspace(home), agreed, event, "0.1.0")
```

```bash
journey usage                     # totals of what was recorded here
journey share --preview --level 2 # exactly what would be sent
```

## How an event is made

facts from `cli.py` / `pipeline.py` → `schema.py` (a versioned dataclass) → `redact.py`
(allowlist, scrub) → `local.py` (`events.jsonl`) and, with level 1 or 2 and
`JOURNEY_OTEL_ENDPOINT`, `otel.py` → your collector.

A field not on its kind's allowlist is dropped. A failed send never fails the command.

## Inside

| File | Job |
|---|---|
| `schema.py` | the kinds of event and the envelope |
| `redact.py` | the allowlist and the scrubbing |
| `local.py` | the workspace's file and its totals |
| `otel.py` | OTLP JSON and the sender |
