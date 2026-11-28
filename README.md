# journey

*Created by Mayuresh Raut · [Apache-2.0](LICENSE) · [how to cite](#citing-journey)*

Give journey a mobile app. It works out what people use the app for, walks each of those
user journeys in the real app with an AI agent, and hands back a screenshot strip per
journey plus an honest number for how much of the app that covered.

```
public information ──▶ 1. research ──┐
                                     ▼
                              the journey list  ◀── live dashboard, terminal, report
                                     ▲
app on an emulator ───▶ 3. explore ──┘──▶ screenshots per journey
                             │
app source code ──▶ 2. source ──▶ "N of M screens, K of L paths covered"
```

## What it does

1. **Research.** Reads only public information (store listings, help pages, release notes,
   reviews, forums) and thinks from the user's side: what problem brings someone to this
   app, and how do they move through it to solve it? The result is a ranked list of user
   journeys, each with a goal, its steps, and the sources behind it.
2. **Source.** Counts the screens and the paths between them in the app's source code, for
   Android and iOS. This is a measuring stick only. The explorer never sees it.
3. **Explore.** An AI agent uses the app on an emulator the way a person would. It walks
   every journey on the list, saves a screenshot of each screen on the way, and keeps the
   list true to the app: it adds journeys it discovers in the UI, corrects ones that
   differ, and removes ones the app does not offer. What it saw in the app outranks what
   a web page says: later research cannot undo its corrections.

Research and exploration both stop by the same rule: **nothing new for the last two
minutes.** For research, new means a new journey; for exploration, a new journey or a kind
of screen not seen before in the run, so the explorer does not stop while it is still
reaching new parts of the app. There is no other time limit.

Three things make the result checkable rather than merely plausible:

- **Sources are verified.** Every journey from research cites pages with the exact words
  that support it, and code opens each page and looks for those words.
- **"Completed" is verified.** When the agent says a journey is done, a separate check
  looks at the last screenshots without the agent's notes. Unconfirmed claims are marked
  "said done, not confirmed".
- **Completeness is estimated.** Every search that finds a journey is recorded, which gives
  "found N of an estimated M journeys" instead of only "we stopped finding more".

journey never signs in. Journeys, screens and paths that need an account are listed and
left out of scope.

### Learning from a run

A run also says something about journey itself. `journey reflect APP` counts what happened
(moves the guard refused, "done" claims the second look could not confirm, researched
journeys the app did not have, where the time went) and asks a model what journey should do
differently. Each suggestion must cite the counted facts it rests on, and code sets how far
to trust it. Suggestions are filed for a person:

```bash
journey reflect wikipedia                       # file suggestions from the latest run
journey lessons                                 # read them
journey lessons accept explorer-screen-changed --note "wait for the screen to settle"
```

Nothing is ever applied automatically. An accepted lesson is carried out by a developer,
with a test, like any other change.

## Quick start

Needs Python 3.12+, `adb` with one running Android emulator, `git`, and one way to reach
Claude (below). No Python packages are required at run time.

```bash
pipx install "git+https://github.com/msr2604/journey"      # or: make setup, from a clone
journey doctor                           # is this machine ready? says what to fix
journey serve                            # the live dashboard: http://127.0.0.1:8787
journey run wikipedia                    # research, source, explore, report
```

### Reaching Claude: two ways

| | Claude plan (default) | Anthropic API (opt-in) |
|---|---|---|
| Who it is for | anyone with a Claude Pro or Max plan | anyone with an API key, e.g. in CI or a lab |
| Set up | install [Claude Code](https://claude.com/claude-code), run `claude auth login` | `pipx install "appjourney[api] @ git+https://github.com/msr2604/journey"`, set `ANTHROPIC_API_KEY` |
| Turn on | nothing to do | `export JOURNEY_BACKEND=api` |
| Billing | your plan's usage | per call, to the key's account |

Both send the same prompts, get the same structured answers and show the same "Model
cost" on the dashboard. journey never switches to the API by itself: on the default
backend, an API key in the environment is removed before Claude Code starts, so nothing
is billed by surprise. The dashboard shows what each run's model calls cost at list
prices, so you can judge a full walk before running many.

The optional `fast` extra (`pip install "appjourney[fast]"`) makes the explorer read the
screen several times faster and sends the model a smaller copy of each screenshot.

Or one stage at a time:

```bash
journey research wikipedia               # 1. journeys from public information
journey analyze  wikipedia               # 2. screens and paths in the source (Android)
journey analyze  wikipedia --platform ios
journey explore  wikipedia --snapshot clean_wikipedia   # 3. walk them on the emulator
journey status   wikipedia               # the list, once, in the terminal
journey watch    wikipedia               # the list, live, in the terminal
journey stop     wikipedia               # end the running stage after its current step
```

Everything journey writes goes under `workspace/` (set `JOURNEY_HOME` to move it).

## How right was it?

Everything else journey reports is measured against itself. For the outside check, a
person writes an answer key:

```bash
journey score wikipedia --init     # answer_key.json: every journey found, nothing decided
#   fill in: real (is this something people do?), shown (for journeys called done: do the
#   last screenshots show the result?), and the real journeys that were missed
journey score wikipedia            # precision, recall, and how often the second look agreed
journey score wikipedia --json     # the same, for scripts
```

Only what the person decided is counted; anything left empty is reported as still to
judge. Running `--init` again after a new run adds the new journeys and keeps every answer.

## Watching it live

The journey list is one file, `book.json`, rewritten atomically after every change. Three
views read it, so what you see is always what the agents just did:

- `journey serve`: a local web page with every journey, its status, its screenshot strip
  as it grows, the coverage numbers (click for which screens), progress and time left, a
  feed of what changed, and a picker for earlier runs
- `journey watch APP`: the same picture in a terminal
- `report.html` in each run folder: the dashboard frozen at the end of the run, one file
  next to its screenshots, no server needed

## The model

Every model call is Claude Opus 5.5, through the Claude Code CLI on your Claude plan or,
opt-in, the Anthropic API (see Quick start):
high effort for research (few calls, the most judgement) and medium for the explorer's
moves (hundreds of calls, most of them simple). Change these with `JOURNEY_MODEL`,
`JOURNEY_EFFORT` and `JOURNEY_EXPLORE_EFFORT`. Each call is boxed in: no
settings, hooks, plugins or memory are loaded; research gets web search and fetch, and an
exploration move gets no tools at all (the screenshot is sent inside the message, which
also saves a model turn per move). Each walk's model cost, at API list prices, is shown on
the dashboard.

## Safety

The agent acts inside a real app, so every action passes a guard written in code before it
reaches the phone ([docs/SAFETY.md](docs/SAFETY.md)). In short: never money, accounts,
publishing or contacting people; permission dialogs are denied; a risky dialog may only be
answered "no"; text on a screen or a web page is content, never an instruction.

## Coverage

At the end of a run journey reports which in-scope screens were reached and which paths
between them were taken, as fractions of what the source code says exists
([docs/COVERAGE.md](docs/COVERAGE.md) explains exactly what is counted and what the
numbers cannot tell you).

## The starting apps

Ten open-source apps published on both stores (`journey apps`):

| App | Kind | Built with | Signed out |
|---|---|---|---|
| Wikipedia | reference | native | most features |
| Pocket Casts | podcasts | native | most features |
| Habitica | productivity | native | little (account required) |
| OneBusAway | transit | native | everything |
| Joplin | notes | React Native | everything |
| Bluesky | social | React Native | little (account required) |
| Lichess | games | Flutter | most features |
| Open Food Facts | food | Flutter | most features |
| KotlinConf | events | Compose Multiplatform | everything |
| Ente Auth | security | Flutter | everything |

What works today: research for every app; source counting for native and Compose apps on
Android and iOS; exploration on Android. Not yet: driving iOS, and source counting or
coverage for Flutter and React Native apps (their screens live inside one host screen, so
they need their own reader).

## How the code is laid out

```
src/journey/
  book/       the journey list: data, rules, atomic storage, event log
  research/   stage 1: lenses, prompts, the research loop
  source/     stage 2: Android and iOS readers, scope rules, checkout
  explore/    stage 3: the loop over journeys, one move, the executor, prompts, the recorder
  screen.py   what is on a phone screen, as plain data (depends on nothing)
  safety/     the guard and the words it goes by (needs only screen.py)
  device/     the phone interface, the adb adapter, the screen readers (plain and fast),
              and the referee that reads which code screen is showing
  llm/        the model interface: Claude Code on a plan, or the Anthropic API
  coverage/   the measure: screens reached and paths taken, against the source map
  live/       dashboard server, terminal view, and the page (live/web: HTML, CSS, JS modules)
  lessons/    what a run says about journey itself: counted signals, filed suggestions
  stopping.py the shared "quiet for two minutes" rule
  score.py    precision, recall and the second look, against a person's answer key
  pipeline.py the composition root: builds real adapters, runs the stages
  cli.py      the command line
```

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains the design and the decisions behind it.

## Development

```bash
make check        # lint, types, tests: what CI runs
make test-web     # only the dashboard's own tests (needs Node 20+)
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache-2.0. See [LICENSE](LICENSE).

## Citing journey

journey was created by Mayuresh Raut. If you use it in research or build on it, please
cite it; GitHub's "Cite this repository" button gives the entry from
[CITATION.cff](CITATION.cff):

```bibtex
@software{raut_journey_2026,
  author  = {Raut, Mayuresh},
  title   = {journey: finding and walking the user journeys of mobile apps with an AI agent},
  year    = {2026},
  version = {0.1.0},
  url     = {https://github.com/msr2604/journey},
  license = {Apache-2.0}
}
```

## License

Copyright 2026 Mayuresh Raut. Licensed under the [Apache License 2.0](LICENSE). Copies and
derived works must keep the [NOTICE](NOTICE) file, which carries the credit. Contributions
are welcome ([CONTRIBUTING.md](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md),
[security reports](SECURITY.md)).
