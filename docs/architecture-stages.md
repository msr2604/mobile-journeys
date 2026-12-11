# The stages

Back to [Architecture](ARCHITECTURE.md). Each stage lives in its own package, with its own
README.

| Stage | Takes | Gives | Package |
|---|---|---|---|
| 1. Research | the app's catalog entry, the public web | journeys in the book, each with quotes | [finder](https://github.com/msr2604/mobile-journey-finder/blob/main/src/journey_finder/README.md) |
| 2. Source | a folder or a git address | `source.json`: screens and paths | [screen-graph](https://github.com/msr2604/mobile-screen-graph) |
| 3. Explore | the book, an emulator | walks, screenshots, statuses | [walker](https://github.com/msr2604/mobile-journey-walker/blob/main/src/journey_walker/explore/README.md) |

## 🔎 Research

- It runs in rounds of a few probes, each from one angle (everyday tasks, settings…).
- A tidy-up call merges duplicates. It may update and remove, never add.
- Every source carries the exact words that support the journey. Code checks the page.
- Which probes found which journeys gives "found N of about M" (Chao2).
- It stays off source-code hosts. See [The model call](safety-data.md#-the-model-call).

## 🗺️ Source

Code is read without building it, by one reader per UI toolkit (Android, iOS, Flutter,
React Native). The source never reaches a model. What is counted: [Coverage](COVERAGE.md).

## 🚶 Explore

The explorer gets the app ready, looks in Settings for missing journeys, then walks the
most important journey not yet walked. When none are left, it looks around.

```mermaid
flowchart LR
  L[look: wait until still] --> R[note code screens showing]
  R --> A[replayer or model picks an action]
  A --> G[guard, read again, guard again]
  G --> D[touch the phone]
  D --> S[save screenshot and move]
  S --> L
```

- A control whose press changed nothing is not pressed again on that screen.
- "Completed" is a claim. A separate call checks the last screenshots. If the result is
  hidden, the agent gets 3 more moves to show it, once.
- A walk that stops short records one reason from a fixed list (`Stopped`) and a sentence.

## ⏱️ When a stage stops

Both stages stop by `journey_core.stopping.QuietWindow`, when both are true:

1. Two minutes have passed since the last new thing (`JOURNEY_QUIET_SECONDS`).
2. At least one whole attempt started and finished since then.

A new thing is a journey, or for exploring, a new kind of screen. The explorer applies the
rule only after every listed journey was tried. Move budgets are safety limits, not goals.
