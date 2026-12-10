# mobile-journeys

[![ci](https://github.com/msr2604/mobile-journeys/actions/workflows/ci.yml/badge.svg)](https://github.com/msr2604/mobile-journeys/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/msr2604/mobile-journeys/blob/main/LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://github.com/msr2604/mobile-journeys/blob/main/docs/GETTING_STARTED.md)
[![PyPI](https://img.shields.io/pypi/v/mobile-journeys.svg)](https://pypi.org/project/mobile-journeys/)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24921515.svg)](https://doi.org/10.5281/zenodo.24921515)

**Point it at a mobile app. It finds out what people use the app for, has an AI agent try
each of those things in the real app, and tells you what worked and what didn't.**

The command is `journey`. It is free and open source, made by Mayuresh Raut.

![An AI agent using the Wikipedia app on an Android emulator, one step at a time: it taps the search box, types "Moon", opens the article, taps "Find in article", types "crater", and finds 62 matches](https://raw.githubusercontent.com/msr2604/mobile-journeys/main/docs/images/walk.gif)

*Above: the agent doing one real task in the Wikipedia app, "find a word in an article".*

## Why

Apps are tested screen by screen. People don't use them that way: they come to *do*
something, like save an article or find the next bus. Those tasks are called **user
journeys**. journey checks the journeys themselves:

- Does each one actually work?
- Does it still work in dark mode, with the biggest text, or in French?
- Could someone using a screen reader or a keyboard get through it?

## How it works

![How journey works. 1, Research: reads public information about the app and lists what people use it for. 2, Source: counts the app's screens from its code. 3, Explore: an AI agent walks each journey on an Android emulator. Then modules ask questions about each walk, and everything shows up on a dashboard and in a report](https://raw.githubusercontent.com/msr2604/mobile-journeys/main/docs/images/stages.svg)

1. **Research.** It reads the app's store page, help pages and release notes, and makes a
   list of journeys, such as "search for an article and read it".
2. **Source.** It counts the app's screens from its code. That gives a number for
   how much of the app the walks reached.
3. **Explore.** An AI agent does each journey on an Android emulator, like a person would,
   and saves a screenshot of every step.
4. **Modules.** Each module asks one question about the saved walks, like "does this work
   in dark mode?". You pick the ones you want.

Each step is also a package you can use on its own:
🔎 [journey-finder](https://github.com/msr2604/mobile-journey-finder) ·
🗺️ [screen-graph](https://github.com/msr2604/mobile-screen-graph) ·
🚶 [journey-walker](https://github.com/msr2604/mobile-journey-walker) ·
♿ [a11y-lens](https://github.com/msr2604/mobile-a11y-lens), all standing on
🧩 [mobile-journey-core](https://github.com/msr2604/mobile-journey-core).

**Careful by design.** Every tap first goes through a guard written in code, which refuses
to pay, sign in, post, delete an account or contact anyone. It is a filter, not a
guarantee: use an emulator with no account or payment method on it.
[More on safety](https://github.com/msr2604/mobile-journeys/blob/main/docs/SAFETY.md).

## What you see

A live dashboard shows each run as it happens:

![The journey dashboard after a walk of the Wikipedia app: what ran last, how many journeys were walked and how each ended, screens covered, time, cost, and the list of journeys](https://raw.githubusercontent.com/msr2604/mobile-journeys/main/docs/images/dashboard.png)

Each journey gets its own page, with every step and screenshot:

![One journey's page: how it ended, a strip of screenshots with what the agent did at each step, and what each module found, such as "fails" for colour and contrast or "no problem found" for the keyboard](https://raw.githubusercontent.com/msr2604/mobile-journeys/main/docs/images/journey-page.png)

Real results from six open-source apps (Wikipedia, Pocket Casts, Joplin and more) are in
the [example](https://github.com/msr2604/mobile-journeys/blob/main/docs/EXAMPLE.md).

## Try it

You need a Mac or Linux machine, Python 3.12+, Android Studio (for the emulator), and a
Claude plan or an Anthropic API key.

```bash
git clone https://github.com/msr2604/mobile-journeys && cd mobile-journeys
make setup && source .venv/bin/activate
journey doctor              # checks your machine and says what to fix
journey run wikipedia       # finds the journeys and walks them: no accessibility checks yet
journey build wikipedia     # the accessibility checks: the default questions about each walk
journey serve               # in a second terminal: the dashboard, at http://127.0.0.1:8787
```

Step by step, with the emulator set-up:
[Getting started](https://github.com/msr2604/mobile-journeys/blob/main/docs/GETTING_STARTED.md).

## The questions you can ask

| Module | The question |
|---|---|
| `reader` | Would a screen reader (simulated in code) lead someone through it? |
| `keys` | Do the controls it needs say they can take keyboard focus? |
| `colours`, `colours:dark` | Is there enough contrast, in light and dark mode? |
| `words` | Are the words plain and clear? |
| `layout` | Does it still fit with the largest text? |
| `motion` | Does anything move or vanish on its own? |
| `by-ear` | Can the agent do it with no picture, from what a simulated screen reader says? |
| `localization:fr` | Is it properly translated? (any language) |

Findings are matched to the WCAG 2.2 rules on a scorecard. You can write your own module:
[Modules](https://github.com/msr2604/mobile-journeys/blob/main/docs/MODULES.md).

## Good to know

- **Android only for now.** It walks apps on an Android emulator. For iOS apps it can
  find journeys and count screens, but not walk them yet.
- **Signed out only.** It never signs in, so it skips anything behind an account.
- **It takes time and costs money.** The walk alone of all 64 Wikipedia journeys took about
  3 hours and $54 at API prices; research and checks come on top. A Claude plan uses its limits.
- **It is not an audit.** It gives evidence from one walk, and a person should check it.
  Read [this](https://github.com/msr2604/mobile-journeys/blob/main/docs/SAFETY.md#using-it-on-someone-elses-app)
  before using it on someone else's app.

## Learn more

- [All the documentation](https://github.com/msr2604/mobile-journeys/blob/main/docs/README.md):
  how it works, every command, the code's parts and how they fit.
- [Contributing](https://github.com/msr2604/mobile-journeys/blob/main/CONTRIBUTING.md) ·
  [Code of conduct](https://github.com/msr2604/mobile-journeys/blob/main/CODE_OF_CONDUCT.md) ·
  [Reporting a security problem](https://github.com/msr2604/mobile-journeys/blob/main/SECURITY.md) ·
  [Changes](https://github.com/msr2604/mobile-journeys/blob/main/CHANGELOG.md)

## 👋 Using it? Tell us

If mobile-journeys helped you, even once, please
[say so with this short form](https://github.com/msr2604/mobile-journeys/issues/new?template=using-this.yml).
It takes a minute. Knowing who uses it, and what for, decides what gets built next. Tick
the box and you are added to [ADOPTERS.md](https://github.com/msr2604/mobile-journeys/blob/main/ADOPTERS.md).

## How to cite

If journey helps your work, please cite it. GitHub's **Cite this repository** button (on
the right of the repository page) gives this entry from
[CITATION.cff](https://github.com/msr2604/mobile-journeys/blob/main/CITATION.cff):

```bibtex
@software{raut_mobile_journeys_2026,
  author  = {Raut, Mayuresh},
  title   = {mobile-journeys: finding and walking the user journeys of mobile apps with an AI agent},
  year    = {2026},
  version = {0.2.2},
  doi     = {10.5281/zenodo.25039562},
  url     = {https://github.com/msr2604/mobile-journeys},
  license = {Apache-2.0}
}
```

Author: Mayuresh Raut ([ORCID 0009-0009-4209-4029](https://orcid.org/0009-0009-4209-4029)).

## License

[Apache License 2.0](https://github.com/msr2604/mobile-journeys/blob/main/LICENSE). You can
use, change and share it freely. Copies must keep the
[NOTICE](https://github.com/msr2604/mobile-journeys/blob/main/NOTICE) file.
