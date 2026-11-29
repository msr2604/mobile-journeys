# Commands, settings and files

- [Commands](#commands)
- [Settings](#settings)
- [What journey writes](#what-journey-writes)

## Commands

`APP` is an app id from `journey apps` (or its name or package): a built-in app or one of
yours from `apps.toml`. `--platform ios` works for `research` and `analyze` only: iOS is
counted from source, and every command that walks an app is Android only.

| Command | What it does |
|---|---|
| `journey apps` | list the apps journey knows: built-in and yours |
| `journey doctor` | check that this machine is ready |
| `journey snapshot save NAME` / `journey snapshot list` | save the emulator as it is now, for walks to start from; list its snapshots |
| `journey run APP [--snapshot NAME] [--rewalk] [--serial ID] [--source FOLDER]` | all three stages, then coverage and the report. The emulator and the app are checked first, before research spends anything. With `--platform ios`: research and the source count, no walk |
| `journey research APP` | stage 1: journeys from public information |
| `journey analyze APP [--platform ios] [--source FOLDER] [--version-tag V]` | stage 2: screens and paths from the source code (cloned, or a folder you name; with `--version-tag`, at the tag for that app version: a clone that is already there is moved to it, and when no tag matches, that is said) |
| `journey explore APP [--snapshot NAME] [--rewalk] [--serial ID]` | stage 3: the agent walks the journeys (Android only); `--rewalk` walks every journey again, not only new ones. `--snapshot` names the starting point for this run instead of the one that is set |
| `journey serve [--port 8787]` | the live dashboard |
| `journey status APP` / `journey watch APP` | the journey list in the terminal, once or live |
| `journey stop APP` | ask the running stage to stop after its current step |
| `journey report APP` | rebuild coverage and the report of the latest run |
| `journey score APP [--fill] [--init] [--json]` | how right the run was, against an answer key you fill in; `--fill` asks you the open questions one at a time |
| `journey modules [--json]` | list the modules: what each finds out and how to pick it |
| `journey build APP [--with LIST] [--journey ID] [--rewalk] [--no-walk] [--snapshot NAME] [--serial ID]` | run modules on the walked journeys. `LIST` is module names separated by commas (`reader,colours:dark,localization:fr`, or `all`); with no list, the modules that need no walk of their own |
| `journey use MODULE --png FILE [--tree JSON] [--want TEXT] [--language CODE] [--json]` | one module on one screenshot from anywhere: no app, no walk, no phone |
| `journey scorecard APP [--json] [--save FILE]` | the accessibility findings against the WCAG 2.2 rules |
| `journey reflect APP` | suggest changes to journey itself from the latest run |
| `journey lessons [accept\|reject\|done ID --note "..."]` | read those suggestions and decide on them |

How a command ends, for scripts:

| Exit code | Meaning |
|---|---|
| 0 | it ran its course (or a person stopped it with `journey stop`) |
| 1 | a stage gave up because the model or the phone kept failing; `journey doctor` found something to fix |
| 2 | it could not start: a wrong name, a missing emulator or app, a setting |
| 3 | it paused at the plan's limit: run it again later and it carries on |
| 130 | interrupted with Ctrl-C |

## Settings

All optional, as environment variables:

| Variable | Default | What it sets |
|---|---|---|
| `JOURNEY_HOME` | `workspace` | where everything is written |
| `JOURNEY_BACKEND` | `plan` | `plan` (Claude Code) or `api` (Anthropic API, billed per call) |
| `JOURNEY_MODEL` | `claude-opus-5-5` | the model for every call |
| `JOURNEY_EFFORT` | `high` | effort for research, lessons and the second look |
| `JOURNEY_EXPLORE_EFFORT` | `medium` | effort for the agent's moves (hundreds of calls) |
| `JOURNEY_ACCESS_EFFORT` | `medium` | effort for the modules' own model calls |
| `JOURNEY_SNAPSHOT` | none | the emulator snapshot every walk starts from (`journey snapshot save NAME`) |
| `JOURNEY_QUIET_SECONDS` | `120` | the stop rule: how long "nothing new" lasts |
| `JOURNEY_RESEARCH_PARALLEL` | `4` | research searches run at once |
| `JOURNEY_MAX_MOVES` | `30` | most moves for one journey (a safety valve, not a goal) |
| `JOURNEY_MAX_FREE_MOVES` | `40` | most moves in a row while looking around freely |
| `JOURNEY_IMAGE_SIDE` | `1200` | longest side of the model's copy of a screenshot (0 = full size) |
| `JOURNEY_SETTLE_SECONDS` | `3` | longest wait for the screen to stop changing (0 = no wait) |
| `JOURNEY_CLAUDE` | found on `PATH` | where the `claude` program is |

## What journey writes

Everything journey writes goes under `workspace/` (set `JOURNEY_HOME` to move it):

```
workspace/apps/wikipedia/android/
  book.json            the journey list (what the dashboard shows)
  events.jsonl         every change to the list, in order
  research/            the raw research answers, for audit
  source.json          screens and paths counted from the source code
  answer_key.json      your answer key, once you start one (journey score)
  results.json         what the modules said, per journey, and the scorecard
  activity.json        what the running command is doing: its steps and how far it is
                       (what the dashboard's "now" card and `journey status` show)
  walks/<walk>/        walks made for modules (plain, by-ear, dark, language-fr...): their
                       own copy of the list and their own runs
  runs/<run>/
    report.html        the dashboard frozen at the end of the run: open it, no server needed
    shots/  thumbs/    every screenshot, full size and small; shots/0001.json is the same
                       screen as a screen reader gets it
    steps.jsonl        every move: what the agent saw, thought and did, timing, cost
    coverage.json      which in-scope screens were reached and which paths were taken
    run.json           the run's settings and how it ended
workspace/lessons.json suggested changes to journey itself
workspace/apps.toml    your own apps (optional)
workspace/sources/     source checkouts, one folder per repository
```

On the dashboard you see, live:

- **What is running now**, in a card at the top: the command, each of its steps (done,
  now, to come), how far the step in hand is, which journey it is on and roughly how long
  that step still needs. When the command is over the card says how it ended; if it paused,
  failed or its process died, it says where it stopped. The card goes away after an hour.
- how many journeys are walked and how each ended, coverage (click "see which" for the
  screens), moves, time and model cost
- the journey being walked, with its screenshot strip
- a log: what changed, or the agent's moves as they happen

While `journey build` makes a walk, the list shows that walk's own copy of the journeys,
and says so above the list. The picker in the header switches between that walk, the
whole list and its earlier runs, and the other walks made for modules.
