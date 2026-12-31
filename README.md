# mobile-journeys

[![ci](https://github.com/msr2604/mobile-journeys/actions/workflows/ci.yml/badge.svg)](https://github.com/msr2604/mobile-journeys/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/msr2604/mobile-journeys/blob/main/LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://github.com/msr2604/mobile-journeys/blob/main/docs/GETTING_STARTED.md)
[![PyPI](https://img.shields.io/pypi/v/mobile-journeys.svg)](https://pypi.org/project/mobile-journeys/)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24921515.svg)](https://doi.org/10.5281/zenodo.24921515)

**Give it a mobile app. It finds what people use the app for. An AI agent tries each of
those things in the real app. You see what worked and what did not.**

The command is `journey`. It is free and open source.

![An AI agent using the Wikipedia app on an Android emulator, one step at a time: it taps the search box, types "Moon", opens the article, taps "Find in article", types "crater", and finds 62 matches](https://raw.githubusercontent.com/msr2604/mobile-journeys/main/docs/images/walk.gif)

*Above: the agent doing one real task in the Wikipedia app, "find a word in an article".*

## 🧭 How it works

People open an app to do something: save an article, find the next bus. Those tasks are
**user journeys**. journey finds them and walks each one on an emulator, fixing the list
as it goes. Then it runs accessibility checks on every walk.

![How journey works. 1, Research: reads public information about the app and lists what people use it for. 2, Source: counts the app's screens from its code. 3, Explore: an AI agent walks each journey on an Android emulator or iOS simulator. Then modules ask questions about each walk, and everything shows up on a dashboard and in a report](https://raw.githubusercontent.com/msr2604/mobile-journeys/main/docs/images/stages.svg)

Each step is also a package you can use alone ([the map](https://github.com/msr2604/mobile-journeys/blob/main/docs/ARCHITECTURE.md#-the-packages)):
[journey-finder](https://github.com/msr2604/mobile-journey-finder) ·
[screen-graph](https://github.com/msr2604/mobile-screen-graph) ·
[journey-walker](https://github.com/msr2604/mobile-journey-walker) ·
[a11y-lens](https://github.com/msr2604/mobile-a11y-lens) ·
[app-depot](https://github.com/msr2604/mobile-app-depot). Shared parts: [journey-core](https://github.com/msr2604/mobile-journey-core).

## 🚀 Start

You need macOS or Linux, Python 3.12+ and Android Studio. You also need a Claude plan
(through Claude Code) or an Anthropic API key.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install "mobile-journeys[fast]"   # fast: reads the phone's screen faster
journey doctor              # checks your machine and says what to fix
journey check MyApp.apk     # from your app to its WCAG report (iOS: a simulator .app)
```

`journey check` says what it will do, how long it may take and what it may cost, then asks.
`--plan` only shows that. Or go one step at a time:

```bash
journey run wikipedia       # finds the journeys and walks them: no accessibility checks yet
journey build wikipedia     # the accessibility checks on each walk
journey wcag wikipedia      # a WCAG 2.1 AA report: one file you can hand on
journey serve               # in a second terminal: the dashboard at http://127.0.0.1:8787
```

Step by step, with the emulator:
[Getting started](https://github.com/msr2604/mobile-journeys/blob/main/docs/GETTING_STARTED.md).

## 📥 Input → 📤 Output

| | |
|---|---|
| **You give** | an app id (six are built in, or add yours), the app on an Android emulator or iOS simulator, and its source code if you have it |
| **You get** | the journey list, a screenshot of every step, how each journey ended, coverage % (or "Coverage: unavailable" with no source), accessibility findings against WCAG 2.2 (the newest version; the report below uses 2.1, the one the ADA rule names), a live dashboard and a `report.html` |
| **It needs** | Python 3.12+, `adb` and an emulator (iOS: a Mac with Xcode and a simulator), and a Claude Code login or an API key |

## 📋 The WCAG 2.1 AA report

`journey wcag APP` lists all 50 rules: what was found, with pictures, and what a person must
still check by hand. Add `--platform ios` for an iPhone app. It reads what the app shows on the
phone, so native, React Native and Flutter apps are all checked.

WCAG 2.1 AA is what the U.S. ADA Title II rule asks of state and local government apps from
April 26, 2027 (April 26, 2028 for places under 50,000 people and special districts). The
report never says an app complies: no tool can.

## 👀 What you see

`journey serve` opens a [dashboard](https://github.com/msr2604/mobile-journeys/blob/main/docs/dashboard.md):
how many journeys worked, who may have trouble, and the biggest problems first.
[Example: six Android apps](https://github.com/msr2604/mobile-journeys/blob/main/docs/EXAMPLE.md)
shows how far the walks got. It lists no accessibility findings for now, and says why.

## ♿ The questions you can ask

| Module | The question |
|---|---|
| `reader` | Would a screen reader (simulated in code) lead someone through it? |
| `keys` | Can every control it needs take keyboard focus? |
| `colours`, `colours:dark` | Is there enough contrast, in light and dark mode? |
| `words` | Are the words plain? |
| `layout` | Does it still fit with the largest text? |
| `motion` | Does anything move or vanish on its own? |
| `by-ear` | Can the agent do it with no picture, only what a screen reader says? |
| `localization:fr` | Is it translated? (any language) |

More, and how to write your own:
[Modules](https://github.com/msr2604/mobile-journeys/blob/main/docs/MODULES.md).

## ⚠️ Limits

- **iOS is walked on a simulator.** iOS coverage counts the screens a walk sees while the app is in front. The `localization` module is Android only.
- **Signed out only.** It never signs in.
- **It costs time and money.** Walking 56 Wikipedia journeys took about 3 hours and $54 at API prices.
- **It is not an audit.** It gives evidence from one walk. A person should check it.
- **Careful, not safe.** A guard in code refuses to pay, sign in, post or delete. Use an emulator with no account on it.

Before you start:
[Responsible use](https://github.com/msr2604/mobile-journeys/blob/main/docs/responsible-use.md) ·
[What leaves your machine](https://github.com/msr2604/mobile-journeys/blob/main/docs/what-leaves-your-machine.md) ·
[Safety](https://github.com/msr2604/mobile-journeys/blob/main/docs/SAFETY.md).

## 📚 More

- [All the documentation](https://github.com/msr2604/mobile-journeys/blob/main/docs/README.md)
- [Contributing](https://github.com/msr2604/mobile-journeys/blob/main/CONTRIBUTING.md) ·
  [Code of conduct](https://github.com/msr2604/mobile-journeys/blob/main/CODE_OF_CONDUCT.md) ·
  [Security](https://github.com/msr2604/mobile-journeys/blob/main/SECURITY.md) ·
  [Changes](https://github.com/msr2604/mobile-journeys/blob/main/CHANGELOG.md)

## 👋 Using it? Tell us

If it helped you, please
[say so with this short form](https://github.com/msr2604/mobile-journeys/issues/new?template=using-this.yml).
It decides what gets built next. Tick the box to join
[ADOPTERS.md](https://github.com/msr2604/mobile-journeys/blob/main/ADOPTERS.md).

## 📝 How to cite

GitHub's **Cite this repository** button gives this entry from
[CITATION.cff](https://github.com/msr2604/mobile-journeys/blob/main/CITATION.cff):

```bibtex
@software{raut_mobile_journeys_2026,
  author  = {Raut, Mayuresh},
  title   = {mobile-journeys: finding and walking the user journeys of mobile apps with an AI agent},
  year    = {2026},
  version = {0.5.1},
  doi     = {10.5281/zenodo.24921515},
  url     = {https://github.com/msr2604/mobile-journeys},
  license = {Apache-2.0}
}
```

Author: Mayuresh Raut ([ORCID 0009-0009-4209-4029](https://orcid.org/0009-0009-4209-4029)).
journey is not affiliated with the makers of the apps it walks.

## 📜 Licence

[Apache License 2.0](https://github.com/msr2604/mobile-journeys/blob/main/LICENSE). Copies
must keep the [NOTICE](https://github.com/msr2604/mobile-journeys/blob/main/NOTICE) file.
