# Architecture

How journey is put together, for people who want to change it or reuse a part. From the
outside: [How it works](HOW_IT_WORKS.md).

## 🧭 The idea

Three stages share one file: the journey list (the *book*). They never call each other.
Research writes it, the explorer reads and changes it, and every view reads it. So a walk
can start days after research, or pick up where another stopped.

```mermaid
flowchart LR
  web[(public web)] --> R[research]
  R -->|add / update / remove| B[(book.json + events.jsonl)]
  B -->|journeys to walk| E[explore]
  E -->|changes, status, screenshots| B
  E <-->|guarded actions, screenshots| D[emulator]
  S[source reader] --> M[(source.json)]
  E -->|which code screens showed| C[coverage]
  M --> C
  B --> L[dashboard · terminal · report]
  C --> L
```

## 📦 The packages

Most parts live in packages of their own. Each one runs alone, so take only what you need.

```mermaid
flowchart TD
  J["📱 mobile-journeys<br/>you want all of it"]
  J --> F["🔎 journey-finder<br/>you want the list of<br/>what people do in an app"]
  J --> W["🚶 journey-walker<br/>you have that list and<br/>want it tried on a phone"]
  J --> L["♿ a11y-lens<br/>you have screenshots<br/>and want them checked"]
  J --> G["🗺️ screen-graph<br/>you have source code and<br/>want its screens and paths"]
  J --> D["📦 app-depot<br/>you need an app's<br/>build on a phone"]
  F --> C["🧩 journey-core<br/>you are writing<br/>a tool like these"]
  W --> C
  L --> C
```

An arrow means "uses". mobile-journeys uses the core directly too. screen-graph and
app-depot need nothing but Python.

| Package | Holds | Run it alone |
|---|---|---|
| [mobile-journey-core](https://github.com/msr2604/mobile-journey-core) | screen types, platform profiles, the model interface, the journey list, folders, the step log | a library |
| [mobile-journey-finder](https://github.com/msr2604/mobile-journey-finder) | research (stage 1) | `journey-finder app.toml` |
| [mobile-screen-graph](https://github.com/msr2604/mobile-screen-graph) | screens and paths from source code (stage 2) | `screen-graph <repo>` |
| [mobile-journey-walker](https://github.com/msr2604/mobile-journey-walker) | the explorer, the phone, the safety guard (stage 3) | `journey-walker <folder> --app app.toml` |
| [mobile-a11y-lens](https://github.com/msr2604/mobile-a11y-lens) | the module contract and the modules | `a11y-lens shot screen.png` |
| [mobile-app-depot](https://github.com/msr2604/mobile-app-depot) | app builds, from a file or a store | `mobile-app-depot add app.apk` |
| mobile-journeys (this repository) | the program, dashboard, coverage, builder, scorecard, lessons, telemetry | `journey` |

## 📚 More

| Page | What it covers |
|---|---|
| [Ports and the book](architecture-ports.md) | the model and phone interfaces; the journey list's rules |
| [The stages](architecture-stages.md) | research, source, explore, and when they stop |
| [Parts and how to split them](architecture-parts.md) | every part and what it may use |
| [Modules and the builder](architecture-modules.md) | modules, the builder, the second pass |
| [Lessons and decisions](architecture-decisions.md) | suggested changes, and rules the code keeps |

`tests/test_architecture.py` checks these boundaries from the imports.
