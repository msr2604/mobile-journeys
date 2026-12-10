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
| `journey run APP [--snapshot NAME] [--reset clear\|snapshot] [--rewalk] [--capture LIST] [--serial ID] [--source FOLDER]` | all three stages, then coverage and the report. It does not run the accessibility checks: `journey build APP` does, and `run` ends by saying so. The emulator and the app are checked first, before research spends anything, including that the phone and the app are in English (see [SAFETY.md](SAFETY.md), "Another language"). With `--platform ios`: research and the source count, no walk |
| `journey research APP` | stage 1: journeys from public information |
| `journey analyze APP [--platform ios] [--source FOLDER] [--version-tag V]` | stage 2: screens and paths from the source code (cloned, or a folder you name; with `--version-tag`, at the tag for that app version: a clone that is already there is moved to it, and when no tag matches, that is said) |
| `journey explore APP [--snapshot NAME] [--reset clear\|snapshot] [--rewalk] [--journey ID] [--capture LIST] [--serial ID]` | stage 3: the agent walks the journeys (Android only); `--rewalk` walks every journey again, not only new ones. `--journey ID` (may be given more than once) walks only those journeys, again even when they were walked, and looks for nothing more; the other journeys keep their walks. An id that is not on the list stops the command before the phone is touched (`journey status APP` shows each id). A named journey keeps its walk and verdict until its own walk starts, and such a run is not shown as the latest full run. `--snapshot` names the starting point for this run instead of the one that is set. `--reset` says how the app is put back between journeys: its data cleared (the default) or the snapshot loaded again ([SAFETY.md](SAFETY.md)). `--capture` also keeps each new screen another way during this walk: `dark`, `large-text`, `motion`, `language=CODE` (default: nothing; `journey build` makes one second pass for what its modules need) |
| `journey serve [--port 8787]` | the live dashboard. When journey is updated on disk while it runs, the page says to restart it (Ctrl-C, then `journey serve` again) |
| `journey affected APP (--files PATH... \| --diff A..B) [--json]` | after a fix: which walked journeys it can touch, so only those are walked again. Changed files (relative to the top of the app's repository, or full paths inside its code; or from `git diff --name-only A..B` in the app's source, read only: one version alone is refused) are matched to the screens the source map says they define, and screens to the journeys whose walks showed them. It prints each journey with those screens, the changed screens no walk showed, every file that defines no known screen, and the `journey explore APP --journey ...` command to run. Only screens are followed: a change in shared code, networking, layouts or strings can touch journeys this cannot see. Needs `journey analyze` and a walk first; reads nothing else and touches no phone |
| `journey status APP` / `journey watch APP` | the journey list in the terminal, once or live; each line ends with the journey's id, for `--journey` |
| `journey stop APP` | ask the running stage to stop after its current step (while modules judge: after the journey being judged; what is judged is kept). When nothing is running it says so and asks nothing. Run the command again later and it carries on: a journey a stop cut short is walked again |
| `journey report APP` | rebuild coverage and the report of the latest run. The report shows screenshots from other runs too, so pass on the whole `runs/` folder with it |
| `journey score APP [--fill] [--init] [--json]` | your own check of the run, from an answer key you fill in: which journeys are real, and whether a "done" was shown. One person's check, not a benchmark ([How it works](HOW_IT_WORKS.md#what-journey-checks-of-itself)); `--fill` asks you the open questions one at a time |
| `journey modules [--json]` | list the modules: what each finds out and how to pick it |
| `journey build APP [--with LIST] [--journey ID] [--rewalk] [--rejudge] [--no-walk] [--snapshot NAME] [--reset clear\|snapshot] [--serial ID]` | run modules on the walked journeys. `LIST` is module names separated by commas (`reader,colours:dark,localization:fr`, or `all`); with no list, the modules that judge the light walk, so the phone is not needed again. A result whose walk and module have not changed since it was judged is kept, not judged again ("not checked" is always tried again); the build says how many it judged and kept. `--rejudge` judges every one again. A walk made again that did not reach a journey keeps its result as it was. Only the results of journeys that are completed count in the scorecard; those of a journey walked again since that ended another way stay in the file. A result judged on an older walk ends the build with a line naming the `--with` list that clears it |
| `journey use MODULE --png FILE [--tree JSON] [--want TEXT] [--language CODE] [--json]` | one module on one screenshot from anywhere: no app, no walk, no phone |
| `journey scorecard APP [--json] [--save FILE]` | the accessibility findings against the WCAG 2.2 rules |
| `journey reflect APP` | suggest changes to journey itself from the latest run |
| `journey lessons [accept\|reject\|done ID --note "..."]` | read those suggestions and decide on them |
| `journey usage` | totals of what journey recorded of its own use in this workspace ([TELEMETRY.md](TELEMETRY.md)) |
| `journey share [--preview] [--level 1\|2] [--last N]` | your telemetry level and where events go; `--preview` prints exactly what would be sent, as OpenTelemetry JSON |
| `journey bench [--out FILE]` | offline benchmark (`make bench`): source counts of the built-in apps' saved source maps and the answer keys' numbers, to `bench/results.json` |

How a command ends, for scripts:

| Exit code | Meaning |
|---|---|
| 0 | it ran its course (or a person stopped it with `journey stop`) |
| 1 | a stage gave up because the model or the phone kept failing, or the app cannot be used signed out past its first screens (no journey was walked); `journey doctor` found something to fix |
| 2 | it could not start: a wrong name, a missing emulator or app, a setting |
| 3 | it paused at the plan's limit: run it again later and it carries on |
| 130 | interrupted with Ctrl-C |

## Settings

All optional, as environment variables:

| Variable | Default | What it sets |
|---|---|---|
| `JOURNEY_HOME` | `workspace` | where everything is written (relative to the folder you run in) |
| `JOURNEY_BACKEND` | `plan` | `plan` (Claude Code) or `api` (Anthropic API, billed per call) |
| `JOURNEY_MODEL` | `claude-opus-5-5` | the model for every call |
| `JOURNEY_EFFORT` | `high` | effort for research, lessons and the second look |
| `JOURNEY_EXPLORE_EFFORT` | `medium` | effort for the agent's moves (hundreds of calls) |
| `JOURNEY_ACCESS_EFFORT` | `medium` | effort for the modules' own model calls |
| `JOURNEY_SNAPSHOT` | none | the emulator snapshot every walk starts from (`journey snapshot save NAME`) |
| `JOURNEY_RESET` | `clear` | how the app is put back between journeys: `clear` its data, or load the `snapshot` again |
| `JOURNEY_QUIET_SECONDS` | `120` | the stop rule: how long "nothing new" lasts |
| `JOURNEY_RESEARCH_PARALLEL` | `4` | research searches run at once |
| `JOURNEY_MAX_MOVES` | `30` | most moves for one journey (a safety valve, not a goal) |
| `JOURNEY_MAX_FREE_MOVES` | `40` | most moves spent looking around freely; the count starts again only after a journey was walked |
| `JOURNEY_IMAGE_SIDE` | `1200` | longest side of the model's copy of a screenshot (0 = full size) |
| `JOURNEY_SETTLE_SECONDS` | `3` | longest wait for the screen to stop changing (0 = no wait) |
| `JOURNEY_CLAUDE` | found on `PATH` | where the `claude` program is |
| `JOURNEY_TELEMETRY` | `local` | what journey records of its own use: `off`, `local` (kept in the workspace, nothing sent), `1` or `2` (also sent, only to `JOURNEY_OTEL_ENDPOINT`). See [TELEMETRY.md](TELEMETRY.md) |
| `JOURNEY_OTEL_ENDPOINT` | none | your OpenTelemetry collector or a vendor's OTLP/HTTP address; nothing is sent without it |
| `JOURNEY_OTEL_HEADERS` | none | headers sent with each event (`api-key=...,x-team=...`); never shown |

## What journey writes

Everything journey writes goes under `workspace/` in the folder you run `journey` from (set
`JOURNEY_HOME` to move it). Run it from another folder and you get a new, empty workspace.
It grows to gigabytes after a few runs (screenshots and source checkouts):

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
  walks/<walk>/        walks made for modules (light, capture: the second pass, by-ear):
                       their own copy of the list and their own runs
  runs/<run>/
    report.html        the dashboard frozen at the end of the run: open it, no server needed.
                       Its pictures come from other runs too: to pass it on, pass on the
                       whole runs/ folder
    shots/  thumbs/    every screenshot, full size and small; shots/0001.json is the same
                       screen as a screen reader gets it; shots/0001.dark.png (and .json)
                       the same screen in dark mode, and so on for what was kept
    steps.jsonl        every move: what the agent saw, thought and did, timing (with
                       how long each read of the screen took), cost
    coverage.json      which in-scope screens this run reached and which paths it took
                       (the app's coverage is all its walks together: docs/COVERAGE.md)
    run.json           the run's settings and how it ended; `screen_reads` in `extra`:
                       the median time one read of the screen took (its elements and a
                       screenshot), the slowest 1 in 10, and how many reads there were
workspace/lessons.json suggested changes to journey itself
workspace/apps.toml    your own apps (optional)
workspace/telemetry/   events.jsonl: what journey recorded of its own use; install: a
                       random id for this workspace (docs/TELEMETRY.md)
workspace/sources/     source checkouts, one folder per repository
```

The dashboard has three views:

- **Now**: what is running, in one card (the command, its steps: done, now, to come; how
  far the step in hand is and roughly how long it still needs). While a journey is being
  walked, the phone's latest screen and the agent's last moves are next to it. Under that,
  the run being made (or the latest one): journeys walked and how each ended, a few
  numbers (coverage, time, cost), and the journeys with their screenshots. "More numbers"
  and the log (the agent's moves, what changed, every event) are one click away. Among
  the numbers: "Reading the screen: 0.8 s a read (slowest 1 in 10: 1.4 s)". About 1 s is
  usual; several seconds means the computer the phone runs on is busy, and the line says
  so (`journey status` shows the same line). Runs saved before reads were timed show
  nothing there rather than a guess.
- **Runs**: every run so far, newest first: the runs of the whole list and every walk made
  for modules (the light walk, the second pass, a walk by ear). Open one to see its
  journeys and screenshots as they were in that run.
- **Issues**: what the modules found, one row per kind of problem with the journeys it was
  found in. The rule-by-rule scorecard and the page to pick modules are linked from it.

In a second pass's run, the screenshot viewer can show each screen as it was kept in dark
mode, with the largest text, or in another language.
