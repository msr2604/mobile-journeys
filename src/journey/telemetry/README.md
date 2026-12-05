# telemetry

What journey records about its own use, kept in the workspace, and sent (only if you set
it up) to an OpenTelemetry endpoint of your choosing. Plain-English details:
[docs/TELEMETRY.md](../../../docs/TELEMETRY.md).

| Item | What |
|---|---|
| **Takes in** | plain facts the program hands it: a command's name, flag names, exit code and time; a walk's counts; score numbers |
| **Gives back** | events in one versioned envelope, a line each in `<workspace>/telemetry/events.jsonl`; the same events as OTLP/HTTP JSON (logs, and a few metrics) |
| **Uses a model** | no |
| **Depends on** | `workspace` (where the file lives), and the standard library only |

It never reads a journey list, a step log, a lesson or a score itself: `cli.py` and
`pipeline.py` gather those facts and pass them in, so nothing it was not handed can end up
in an event.

## Use it alone

```python
from journey import telemetry
from journey.workspace import Workspace

agreed = telemetry.Consent("2", "http://127.0.0.1:4318")   # level, your collector
event = telemetry.Command("apps", ("--json",), 0, "<1s")
kept = telemetry.record(Workspace(home), agreed, event, "0.1.0")
print(telemetry.preview(telemetry.local.read(Workspace(home)), 2, "0.1.0", last=1))
```

```bash
journey usage                     # totals of what was recorded here
journey share --preview --level 2 # exactly what would be sent
```

## How an event is made

```mermaid
flowchart LR
    F["facts from cli / pipeline"] --> S["schema.py<br/>a versioned dataclass"]
    S --> R["redact.py<br/>allowlist, scrub"]
    R --> L[("events.jsonl<br/>local.py")]
    R --> O["otel.py<br/>OTLP JSON"]
    O -- "level 1 or 2 and<br/>JOURNEY_OTEL_ENDPOINT" --> E["your collector"]
```

- **Allowlist, not blocklist.** A field not listed for its kind is dropped, whatever it
  holds. Some names (`thinking`, `screen`, `text`, `tree`, `target`, `showing`,
  `signature`, `shot`, `thumb` and more) may never be listed; a test checks it.
- **One function builds what is sent.** `journey share --preview` prints what
  `otel.payloads` builds, the function the sender itself uses.
- **A failed send is not a failed command.** At most a few seconds' wait, one line in
  the log, and the event stays in the workspace.

## Inside

`schema.py` the kinds of event and the envelope · `redact.py` the allowlist and the
scrubbing · `local.py` the workspace's file and its totals · `otel.py` OTLP JSON and the
sender
