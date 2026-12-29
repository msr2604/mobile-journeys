# Parts and how to split them

Back to [Architecture](ARCHITECTURE.md).

Each part has one job and a written list of what it may use: `ALLOWED` in
`tests/test_architecture.py`. The test fails on any other import.

## 🧩 Parts in this repository

| Part | Its job | May use |
|---|---|---|
| `coverage/` | screens reached and paths taken, against the source map | `source`, `screen` |
| `builder/` | runs the picked modules and files `results.json` | the book, `explore`, `module`, `platform`, `scorecard`, `wcag21`, `screen`, `imaging`, `record` |
| `scorecard/` | findings laid against the WCAG 2.2 rules | nothing |
| `wcag21/` | the report on the 50 WCAG 2.1 A and AA rules | nothing |
| `checkup.py` | what `journey check` will do, how long and at what cost | nothing |
| `lessons/` | counted facts from a run, suggested changes for a person | `book`, `errors`, `llm` |
| `telemetry/` | what journey records of its own use | `workspace` |
| `live/`, `report.py` | dashboard, terminal view, run report (read only) | the other parts' records |
| `score.py` | precision and recall against an answer key | `book`, `errors` |
| `activity.py` | what a running command is doing (`activity.json`) | `book`, `errors`, `workspace` |
| `source.py` | the only door to mobile-screen-graph | `catalog`, `errors` |
| `catalog.py` | the list of known apps | `errors` |
| `pipeline.py`, `cli.py`, `doctor.py`, `config.py` | build the real tools and run the stages | everything |

Each part says what it takes in, gives back and depends on. A folder part says it in its
README. A one-file part (`score.py`, `activity.py`, `source.py`) says it in its docstring.
`tests/test_docs.py` checks both.

## 📦 Parts in sister packages

The other parts live in the [packages](ARCHITECTURE.md#-the-packages). In `ALLOWED` they
keep their short name: `journey_core.screen` is the part `screen`. Each package checks its
own insides.

```mermaid
flowchart TB
  cli[cli · pipeline] --> views[live · report] & stages[research · explore · source] & builder
  views --> book[(book)] & coverage
  builder --> module[module contract] & scorecard
  stages --> llm[llm] & book & safety[guard]
  coverage --> source
```

## ✂️ How to split a part out

1. Copy the part and rename its imports.
2. Take its tests. Stand-ins come from `journey_core.testing`.
3. Keep the Apache-2.0 `LICENSE`, the `NOTICE` and a citation file.
4. Depend on the new package in journey and delete the copy.
5. Add the package to `SISTERS` in `tests/test_architecture.py`.

A new import between parts is a design choice: change `ALLOWED` in the same commit. A
name that starts with `_` belongs to its file; a test fails when another file uses it.
