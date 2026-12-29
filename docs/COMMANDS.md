# Commands

Every `journey` command. `APP` is an id from `journey apps`. `--help` gives the full text.

Also here: [Settings](settings.md) · [Files it writes](files.md) ·
[Exit codes](troubleshooting.md).

## 🚀 Set up

| Command | What it does |
|---|---|
| `journey apps` | list the apps journey knows: built-in and yours |
| `journey doctor` | check that this machine is ready |
| `journey snapshot save NAME` | save the emulator as it is now, for walks to start from |
| `journey snapshot list` | list the emulator's snapshots |

## 🚶 Find and walk

| Command | What it does |
|---|---|
| `journey run APP` | research, source and explore, then the report |
| `journey research APP` | stage 1: journeys from public pages |
| `journey analyze APP --source FOLDER` | stage 2: count screens and paths in the code |
| `journey explore APP --journey ID` | stage 3: walk only this journey again |
| `journey explore APP --rewalk` | walk every journey again, not only new ones |
| `journey stop APP` | stop the running stage after its current step |
| `journey affected APP --diff A..B` | which walked journeys a code change can touch |

`run` and `explore` also take `--snapshot NAME`, `--reset clear|snapshot`, `--serial ID`
and `--capture LIST`. Every app command takes `--platform ios` to work on an iOS simulator.
It has no snapshots, so each journey starts from a fresh install, and it captures no
other languages.

## ♿ Check

| Command | What it does |
|---|---|
| `journey check FILE` | from an app's build to its WCAG 2.1 AA report, in one go |
| `journey check APP --platform ios` | the same, for an app journey knows |
| `journey check APP --platform android --plan` | only say what it would do, how long and at what cost |
| `journey modules` | list the modules and how to pick them |
| `journey build APP` | run the default modules on the walked journeys |
| `journey build APP --with all` | also the modules that need a second pass on the phone |
| `journey build APP --with reader,colours:dark,localization:fr` | the modules you name |
| `journey build APP --with by-ear --journey ID` | one opt-in module, on one journey |
| `journey build APP --no-walk` | judge saved walks only: never touch the phone |
| `journey use reader --png shot.png --tree shot.json` | one module on one screenshot: no app, no phone |
| `journey scorecard APP --save card.md` | the findings against the WCAG 2.2 rules |
| `journey wcag APP --platform ios --save report.html` | a WCAG 2.1 AA report to hand on: all 50 rules, what was found, what to check by hand |
| `journey wcag APP --merge` | the same, with a short list of what to fix on top: the same problem on many screens is told once (one question to the model) |

`check` finds the app's main tasks, walks the 20 most important (`--tasks N`), judges the
screens and writes the report. It asks before it starts; `--yes` starts at once. What is
done is not done again, so the same command carries on after a pause. A new version of the
app is walked again. An iOS build must be made for the simulator.

## 👀 Look

| Command | What it does |
|---|---|
| `journey serve --port 8787` | the live dashboard ([Dashboard](dashboard.md)) |
| `journey status APP` | the journey list in the terminal, once |
| `journey watch APP` | the same, live |
| `journey report APP` | rebuild coverage and `report.html` of the latest run |

## 🧪 Judge journey itself

| Command | What it does |
|---|---|
| `journey score APP --fill` | your answer key, one question at a time ([Self-checks](self-checks.md)) |
| `journey reflect APP` | suggest changes to journey from the latest run |
| `journey lessons` | list those suggestions; `accept`, `reject` or `done` one |
| `journey bench --out bench/results.json` | offline numbers from saved source maps and answer keys |
| `journey usage` | totals of what journey recorded of its own use |
| `journey share --preview` | exactly what telemetry would send ([Telemetry](TELEMETRY.md)) |

`journey status` and `journey watch` end each journey's line with its id, for `--journey`.
