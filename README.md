# mobile-journeys

[![ci](https://github.com/msr2604/mobile-journeys/actions/workflows/ci.yml/badge.svg)](https://github.com/msr2604/mobile-journeys/actions/workflows/ci.yml)

**Give it a mobile app. It works out what people use the app for, walks each of those
user journeys in the real app with an AI agent, and shows you what it found.**

*Created by Mayuresh Raut · [Apache-2.0](https://github.com/msr2604/mobile-journeys/blob/main/LICENSE) · [how to cite](#citing) · the command
you type is `journey`*

![The journey dashboard after a walk of the Wikipedia app. Three tabs: Now, Runs, Issues. Now shows what ran last, then the latest full run: journeys walked and how each ended, screens covered, time, model cost, rules with issues, and the list of journeys](https://raw.githubusercontent.com/msr2604/mobile-journeys/main/docs/images/dashboard.png)

*The picture is an earlier, shorter walk of Wikipedia (42 journeys, 34 minutes) than the
one in the [example](https://github.com/msr2604/mobile-journeys/blob/main/docs/EXAMPLE.md).*

## What you get

- **The app's user journeys, found for you.** From public information only (store listing,
  help pages, release notes), each with the pages it cites. Code checks each cited quote
  on its page; few are found word for word, and the walk is what confirms a journey.
- **A screenshot strip for every journey.** An AI agent walks each one on an Android
  emulator, the way a person would, and keeps the list true to what the app really does.
- **An honest coverage number.** Screens reached and paths taken, measured by the phone
  against the app's source code, never by the model.
- **Answers to the questions you pick.** Does what a screen reader would say (simulated in
  code, web content not judged) lead through this journey? Does it work in dark mode,
  with the largest text, in French? Each question is a
  [module](#modules) that stands alone; most also work on a single screenshot.
- **Safety written in code.** Every action passes a guard before it reaches the phone. It
  is built to refuse paying, signing in, publishing and contacting anyone. It goes by the
  words on screen: where nothing under a tap can be read (a map, a game), the tap is only
  held to the app's own window and to a screen with no price. [What it covers, and its limits](https://github.com/msr2604/mobile-journeys/blob/main/docs/SAFETY.md).
- **Some checks of its own results.** Every "done" gets a second look from the
  screenshots alone (the same model, without the agent's notes), and you can mark the
  journeys yourself in an answer key. Neither is an independent benchmark.

## Quick start

You need Python 3.12+, git, Android Studio (for `adb` and an emulator with the app
installed), and a Claude plan or an Anthropic API key.

```bash
git clone https://github.com/msr2604/mobile-journeys && cd mobile-journeys
make setup && source .venv/bin/activate
journey doctor              # is this machine ready? says what to fix
journey run wikipedia       # find the journeys, count the source, walk the app
journey build wikipedia     # then ask the default questions about each journey
```

To watch, run `journey serve` in a second terminal from the same folder (the workspace is
`./workspace` of the folder you run in) and open http://127.0.0.1:8787.

The full walk-through, including the emulator and its snapshot, is in
[Getting started](https://github.com/msr2604/mobile-journeys/blob/main/docs/GETTING_STARTED.md).

## How it works

![How journey works: research fills the journey list from public information; the source stage counts screens and paths from the app's code; an AI agent walks each journey on an Android emulator, which gives coverage and the walks the modules judge; all of it feeds the dashboard and the report](https://raw.githubusercontent.com/msr2604/mobile-journeys/main/docs/images/stages.svg)

1. **Research** reads public information and lists what people do in the app.
2. **Source** counts the app's screens and paths from its code. It is a measuring stick
   only: the agent never sees it.
3. **Explore** has an AI agent walk every journey, behind the guard, saving a screenshot
   of each screen. What the app shows outranks what a web page said.
4. **Modules** then judge the saved walks, with no need to walk again.

More, with a diagram of one move of the agent: [How it works](https://github.com/msr2604/mobile-journeys/blob/main/docs/HOW_IT_WORKS.md).

## Modules

A module is one question about a walked journey. You pick the ones you want.

| Pick | The question |
|---|---|
| `reader` | Does what a screen reader would say lead through it? (simulated; web content not judged) |
| `keys` | Does every control it needs say it can take focus, with no gesture a key cannot make? |
| `colours`, `colours:dark` | Does it work for people who see colour and contrast differently? |
| `words` | Are the app's own words plain? |
| `layout` | Does it still fit with the largest text? |
| `motion` | Does a screen move by itself, or show messages that vanish? |
| `by-ear` | Can the agent find its own way through it with no picture at all? |
| `localization:fr` | Is it properly translated (any language code)? |

```bash
journey build wikipedia --with reader,colours:dark   # these two, on every completed journey
journey use colours --png shot.png                   # one module, one screenshot, no app
journey scorecard wikipedia                          # the findings against WCAG 2.2
```

How they run, what they cost and how to read a result: [Modules](https://github.com/msr2604/mobile-journeys/blob/main/docs/MODULES.md).
Writing your own takes one file: [Writing a module](https://github.com/msr2604/mobile-journeys/blob/main/docs/WRITING_A_MODULE.md).

## How it is structured

journey is built from parts that each do one job and can be used on their own. A test
holds the list of what each part may depend on. Every part has its own short README.

| Part | What it does |
|---|---|
| [research](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/research/README.md) | journeys from public information, with checked quotes |
| [source](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/source/README.md) · [coverage](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/coverage/README.md) | screens and paths from Android and iOS code; what a walk reached |
| [explore](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/explore/README.md) | the agent's walk: one move, replay, the second look |
| [safety](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/safety/README.md) | the guard every action passes |
| [platform](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/platform/README.md) | what differs from Android to iOS: ids, system packages, kinds of control |
| [device](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/device/README.md) · [llm](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/llm/README.md) | the phone and the model, each behind a small interface |
| [book](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/book/README.md) | the journey list that every stage shares |
| modules: [screenreader](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/screenreader/README.md) · [keys](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/keys/README.md) · [colors](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/colors/README.md) · [words](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/words/README.md) · [layout](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/layout/README.md) · [motion](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/motion/README.md) · [localization](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/localization/README.md) | one question each, same input and output |
| [scorecard](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/scorecard/README.md) | findings laid against the WCAG 2.2 rules |
| [builder](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/builder/README.md) | runs the picked modules on walked journeys and files what they say |
| [live](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/live/README.md) | the dashboard, the terminal view and the report |
| [lessons](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/lessons/README.md) | what a run suggests changing in journey itself |
| [telemetry](https://github.com/msr2604/mobile-journeys/blob/main/src/journey/telemetry/README.md) | what journey records of its own use; sent only where you point it |

The design and its decisions: [Architecture](https://github.com/msr2604/mobile-journeys/blob/main/docs/ARCHITECTURE.md).

## What works today

| Stage | Android | iOS |
|---|---|---|
| Research | yes | yes |
| Counting screens and paths from source | native, Compose, Flutter, React Native | native, SwiftUI, Flutter, React Native |
| Walking the app, coverage, modules | yes | no: iOS is counted from source only |

Six open-source apps are built in, and any other app works too, including a private one:
[Apps](https://github.com/msr2604/mobile-journeys/blob/main/docs/APPS.md).

## What it does not do

- **Walks on an Android emulator only.** No physical phone, no iOS walks.
- **Signed out only.** It never signs in, so journeys behind an account are out of scope.
- **Walks in English only.** A phone or app set to another language is refused.
- **macOS and Linux only.** It does not start on Windows (it needs `fcntl`).
- **Needs Claude:** a Claude Code login (a Pro or Max plan) or an Anthropic API key.
- **Costs real time and money.** The walk alone of the Wikipedia example: 64 journeys,
  1,281 moves, 3 h 03 min, $53.60 at API prices, before research, the second look and
  the modules. A full run plus modules costs more. The default model is the dearest one
  (`JOURNEY_MODEL` changes it); on a plan, a run uses up plan limits instead.
- **Not an audit.** Findings are machine evidence from one walk. Walks are real traffic to
  the app's servers. Before using it on someone else's app, read
  [Using it on someone else's app](https://github.com/msr2604/mobile-journeys/blob/main/docs/SAFETY.md#using-it-on-someone-elses-app).

## Documentation

| Page | What it covers |
|---|---|
| [Example: six apps](https://github.com/msr2604/mobile-journeys/blob/main/docs/EXAMPLE.md) | what walks of six real apps gave: journeys, coverage, scorecards, time and cost |
| [Getting started](https://github.com/msr2604/mobile-journeys/blob/main/docs/GETTING_STARTED.md) | install, set up the emulator, first run, troubleshooting |
| [How it works](https://github.com/msr2604/mobile-journeys/blob/main/docs/HOW_IT_WORKS.md) | the stages, one move, how a journey ends, what is checked and what is not |
| [Commands, settings and files](https://github.com/msr2604/mobile-journeys/blob/main/docs/COMMANDS.md) | every command, every setting, what is written where |
| [Modules](https://github.com/msr2604/mobile-journeys/blob/main/docs/MODULES.md) · [Writing a module](https://github.com/msr2604/mobile-journeys/blob/main/docs/WRITING_A_MODULE.md) | using them; adding one |
| [Apps](https://github.com/msr2604/mobile-journeys/blob/main/docs/APPS.md) | the built-in apps, adding your own, private repositories |
| [Safety](https://github.com/msr2604/mobile-journeys/blob/main/docs/SAFETY.md) | what the guard refuses, its limits, using it on someone else's app |
| [Telemetry](https://github.com/msr2604/mobile-journeys/blob/main/docs/TELEMETRY.md) | what journey records of its own use; off, local (default) or sent to your own OpenTelemetry endpoint |
| [Coverage](https://github.com/msr2604/mobile-journeys/blob/main/docs/COVERAGE.md) | how the coverage number is measured |
| [Architecture](https://github.com/msr2604/mobile-journeys/blob/main/docs/ARCHITECTURE.md) | how the parts fit, and how to split one out |
| [Glossary](https://github.com/msr2604/mobile-journeys/blob/main/docs/GLOSSARY.md) | the words journey uses |

## Contributing

Contributions are welcome: [CONTRIBUTING.md](https://github.com/msr2604/mobile-journeys/blob/main/CONTRIBUTING.md),
[code of conduct](https://github.com/msr2604/mobile-journeys/blob/main/CODE_OF_CONDUCT.md), [security reports](https://github.com/msr2604/mobile-journeys/blob/main/SECURITY.md). Using journey? Add
a line to [ADOPTERS.md](https://github.com/msr2604/mobile-journeys/blob/main/ADOPTERS.md).

## Citing

journey was created by Mayuresh Raut
([ORCID 0009-0009-4209-4029](https://orcid.org/0009-0009-4209-4029)). If you use it or
build on it, please cite it. GitHub's "Cite this repository" button gives the entry from
[CITATION.cff](https://github.com/msr2604/mobile-journeys/blob/main/CITATION.cff):

```bibtex
@software{raut_mobile_journeys_2026,
  author  = {Raut, Mayuresh},
  title   = {mobile-journeys: finding and walking the user journeys of mobile apps with an AI agent},
  year    = {2026},
  version = {0.1.0},
  url     = {https://github.com/msr2604/mobile-journeys},
  license = {Apache-2.0}
}
```

## License

Copyright 2026 Mayuresh Raut. Licensed under the [Apache License 2.0](https://github.com/msr2604/mobile-journeys/blob/main/LICENSE). Copies and
derived works must keep the [NOTICE](https://github.com/msr2604/mobile-journeys/blob/main/NOTICE) file, which carries the credit.
