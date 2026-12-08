# Documentation

Start with the [README](../README.md) for what journey is. Then:

| If you want to... | Read |
|---|---|
| see what a run gives, without running it | [Example: six apps](EXAMPLE.md) |
| run it for the first time | [Getting started](GETTING_STARTED.md) |
| understand what it does | [How it works](HOW_IT_WORKS.md) |
| look up a command, a setting or a file | [Commands, settings and files](COMMANDS.md) |
| ask questions about the walked journeys | [Modules](MODULES.md) |
| add a question of your own | [Writing a module](WRITING_A_MODULE.md) |
| use it on your own app | [Apps](APPS.md) |
| know what it will never do | [Safety](SAFETY.md) |
| know what it records of its own use, and where that goes | [Telemetry](TELEMETRY.md) |
| trust the coverage number | [Coverage](COVERAGE.md) |
| change the code or take a part of it | [Architecture](ARCHITECTURE.md), [Contributing](../CONTRIBUTING.md) |
| look up a word | [Glossary](GLOSSARY.md) |
| publish a version | [Releasing](../RELEASING.md) |

## How the code is structured

journey is built from parts that each do one job and can be used on their own. A test
holds the list of what each part may depend on. Every part has its own short README.

| Part | What it does |
|---|---|
| [research](https://github.com/msr2604/mobile-journey-finder/blob/main/src/journey_finder/README.md) | journeys from public information, with checked quotes |
| [source](https://github.com/msr2604/mobile-screen-graph) (the mobile-screen-graph package) · [coverage](../src/journey/coverage/README.md) | screens and paths from Android and iOS code; what a walk reached |
| [explore](https://github.com/msr2604/mobile-journey-walker/blob/main/src/journey_walker/explore/README.md) | the agent's walk: one move, replay, the second look |
| [safety](https://github.com/msr2604/mobile-journey-walker/blob/main/src/journey_walker/safety/README.md) | the guard every action passes |
| [platform](https://github.com/msr2604/mobile-journey-core/blob/main/src/journey_core/platform/README.md) | what differs from Android to iOS: ids, system packages, kinds of control |
| [device](https://github.com/msr2604/mobile-journey-walker/blob/main/src/journey_walker/device/README.md) · [llm](https://github.com/msr2604/mobile-journey-core/blob/main/src/journey_core/llm/README.md) | the phone and the model, each behind a small interface |
| [book](https://github.com/msr2604/mobile-journey-core/blob/main/src/journey_core/book/README.md) | the journey list that every stage shares |
| modules: [screenreader](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/screenreader/README.md) · [keys](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/keys/README.md) · [colors](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/colors/README.md) · [words](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/words/README.md) · [layout](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/layout/README.md) · [motion](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/motion/README.md) · [localization](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/localization/README.md) | one question each, same input and output |
| [scorecard](../src/journey/scorecard/README.md) | findings laid against the WCAG 2.2 rules |
| [builder](../src/journey/builder/README.md) | runs the picked modules on walked journeys and files what they say |
| [live](../src/journey/live/README.md) | the dashboard, the terminal view and the report |
| [lessons](../src/journey/lessons/README.md) | what a run suggests changing in journey itself |
| [telemetry](../src/journey/telemetry/README.md) | what journey records of its own use; sent only where you point it |

The design and its decisions: [Architecture](ARCHITECTURE.md).

The design and its decisions: [Architecture](ARCHITECTURE.md).

## What works today

| Stage | Android | iOS |
|---|---|---|
| Research | yes | yes |
| Counting screens and paths from source | native, Compose, Flutter, React Native | native, SwiftUI, Flutter, React Native |
| Walking the app, coverage, modules | yes | no: iOS is counted from source only |

Six open-source apps are built in, and any other app works too, including a private one:
[Apps](APPS.md).

