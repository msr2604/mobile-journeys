# Settings

All optional environment variables. A flag on the command wins.

## 🔧 The model

| Variable | Default | What it sets |
|---|---|---|
| `JOURNEY_BACKEND` | `plan` | `plan` (Claude Code login) or `api` (Anthropic API, billed per call) |
| `JOURNEY_MODEL` | `claude-opus-5-5` | the model for every call |
| `JOURNEY_EFFORT` | `high` | effort for research, lessons and the second look |
| `JOURNEY_EXPLORE_EFFORT` | `medium` | effort for the agent's moves (hundreds of calls) |
| `JOURNEY_ACCESS_EFFORT` | `medium` | effort for the modules' model calls |
| `JOURNEY_CLAUDE` | found on `PATH` | where the `claude` program is |

## 🚶 The walk

| Variable | Default | What it sets |
|---|---|---|
| `JOURNEY_SNAPSHOT` | none | the emulator snapshot every walk starts from |
| `JOURNEY_RESET` | `clear` | between journeys: `clear` the app's data, or load the `snapshot` again |
| `JOURNEY_QUIET_SECONDS` | `120` | the stop rule: how long "nothing new" lasts |
| `JOURNEY_RESEARCH_PARALLEL` | `4` | research searches run at once |
| `JOURNEY_MAX_MOVES` | `30` | most moves for one journey (a safety valve, not a goal) |
| `JOURNEY_MAX_FREE_MOVES` | `40` | most moves spent looking around freely |
| `JOURNEY_IMAGE_SIDE` | `1200` | longest side of the model's copy of a screenshot (0 = full size) |
| `JOURNEY_SETTLE_SECONDS` | `3` | longest wait for the screen to stop changing |

## 📁 Files and telemetry

| Variable | Default | What it sets |
|---|---|---|
| `JOURNEY_HOME` | the nearest `workspace` folder | where everything is written ([Files](files.md)) |
| `JOURNEY_TELEMETRY` | `local` | `off`, `local`, `1` or `2` ([Telemetry](TELEMETRY.md)) |
| `JOURNEY_OTEL_ENDPOINT` | none | your OpenTelemetry collector; nothing is sent without it |
| `JOURNEY_OTEL_HEADERS` | none | headers sent with each event; never shown |

## 💡 Example

```bash
export JOURNEY_TELEMETRY=off                 # record nothing of journey's own use
export JOURNEY_MAX_MOVES=20                  # shorter walks
journey explore wikipedia --rewalk
```
