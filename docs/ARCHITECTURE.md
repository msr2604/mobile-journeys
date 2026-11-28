# Architecture

## The idea in one paragraph

Three stages share one piece of state, the journey list (the *book*). Research writes it,
the explorer reads it as its starting point and keeps changing it, and every live view
reads the same file. The stages never call each other; they only meet in the book. That
is what lets research finish on Monday and exploration start on Tuesday, or a second
explorer pick up where the first stopped.

```mermaid
flowchart LR
  web[(public web)] --> R[research]
  R -->|add / update / remove| B[(book.json + events.jsonl)]
  B -->|journeys to walk| E[explore]
  E -->|add / update / remove, status, screenshots| B
  E <-->|guarded actions, screenshots| D[device]
  S[source reader] --> M[(source.json)]
  E -->|what was showing| C[coverage]
  M --> C
  B --> L[dashboard · terminal · report]
  C --> L
```

## Ports and adapters

The stage logic depends on two small interfaces and nothing else from the outside world:

| Interface | What it promises | Adapter today |
|---|---|---|
| `journey.llm.LLM` | one structured answer for a request (optionally with web tools or screenshots) | `ClaudeCodeLLM`: headless Claude Code on a Claude plan (default); `AnthropicAPILLM`: the Anthropic API, opt-in with `JOURNEY_BACKEND=api` |
| `journey.device.Device` | look at the screen; perform raw input | `AndroidDevice`: adb, nothing installed on the device |

`pipeline.py` is the composition root: the only module that constructs real adapters. The
tests construct fakes instead (`tests/fakes.py`: a scripted model, a hand-moved clock, a
phone that is a small state machine), so the whole pipeline runs in milliseconds with no
network, no emulator and no model.

Inside the Android adapter the element tree is read through a third small interface,
`TreeReader`: plain `uiautomator dump`, or a helper that keeps one connection open on the
device and is several times faster. The fast one is optional; if it dies mid-run (an
emulator snapshot load kills it) it reconnects once and then hands over to the plain one.

The boundaries on this page are checked, not just described: `tests/test_architecture.py`
reads every import and fails when research imports the source reader or the explorer,
when the explorer imports the source map, when anything but `pipeline.py` picks a real
tool, or when the dashboard imports more than each stage's records.

iOS is source-count only today: research and the source reader work for iOS, and nothing
walks an iOS app. Adding iOS driving means one new `Device` adapter. Adding another model provider means one
new `LLM` adapter. Neither touches research, exploration or the book.

## The book

`journey.book` is the heart of the system and has no I/O in its rules:

- `model.py`: immutable dataclasses (`Journey`, `Shot`, `Evidence`, `Event`) and statuses.
- `ops.py`: the three changes an agent may ask for (add, update, remove), parsed from
  model JSON into typed, bounded data. Malformed input is dropped, never guessed.
- `book.py`: the aggregate. Every change goes through a method, returns an `Event`, and is
  handed to a sink. Rules that keep the list trustworthy live here, in code, not in
  prompts:
  - adding a journey that is already listed updates it instead
  - a journey that needs an account is out of scope: listed, never walked
  - nothing is deleted; a removal marks the journey and keeps the reason
  - a journey that was walked to its result cannot be removed
- `store.py`: the sink. After every event the snapshot (`book.json`) is rewritten with a
  write-then-rename, so readers never see half a file and a crash loses nothing that was
  applied; the event is appended to `events.jsonl` for the live feed and for audit.
  One writer at a time: an open store holds an exclusive lock on the app's folder, so two
  processes can never overwrite each other's changes. Readers need no lock.

## Stage 1: research

`Researcher` runs rounds. A round sends a few *probes* at once; each probe looks from one
*lens* (the product's purpose, everyday tasks, setup and settings, what users say, then
newcomers, power users, recent features...) with web search and fetch, sees the list so
far, and returns only its changes. Changes land in the book the moment a probe finishes,
so the list grows live. After a round, one tidy-up call merges the duplicates that
parallel probes create; it may update and remove, never add.

Research reads public pages only and is blocked from source-code hosts and app-binary
sites: how people use a product is a different question from how it is built.

Two mechanisms turn the list from plausible into checkable:

- **Quotes, checked by code** (`research/sources.py`). Each source carries the exact words
  that support the journey. After every round a plain HTTP client (public hosts only,
  robots.txt respected) opens the page and looks for the quote; the verdict (found, not
  found, unreachable) is stored on the source. No model is involved in the check.
- **Sightings and an estimate** (`research/estimate.py`). Each probe also reports which
  listed journeys it found evidence for, so every journey knows how many independent
  searches found it. From those counts the Chao1 estimator gives "found N of an estimated
  M". It is a floor, shown beside the stop rule, not a replacement for it. When the tidy-up
  merges duplicates, the kept journey takes over the other's sightings and sources.

## Stage 2: source

`journey.source` reads code without building it (regex-level, no toolchain, seconds on a
large repository):

- `scan.py`: files, comments, class declarations, references
- `android.py` / `ios.py`: what a screen is on each platform, and Compose navigation
- `scope.py`: which screens and paths count (sign-in, internal, unlinked, behind a safety limit), each with a
  written reason
- `checkout.py`: a folder you point at, or a shallow clone (at the tag for an app version
  when `journey analyze --version-tag` names one; an existing checkout is used as it is),
  from any git address (GitHub's owner/name, an https or ssh URL on any
  server, private ones included). Cloning uses the person's own git sign-in; git is never
  left at a password prompt, and tokens in URLs are masked. The source never reaches a
  model.

Apps come from the built-in `catalog.toml` and, optionally, the person's own `apps.toml` in
the workspace folder (same format; theirs replace built-in apps with the same id).

See [COVERAGE.md](COVERAGE.md) for what is counted and the known blind spots.

## Stage 3: explore

Before the first journey the explorer *gets ready*: it opens the app fresh and clears
whatever a first launch puts in the way (welcome pages, permission prompts, tips), within a
small move budget. Those moves belong to no journey, so first-launch screens are not charged
to whichever journey happens to be walked first.

`Explorer` (`explore/agent.py`) is then one loop with two modes. *Walking*: take the most important journey not yet
walked, reopen the app, and move one model-chosen action at a time until the model says
the journey is completed, blocked or not available. *Looking around*: when nothing is left
to walk, explore freely for journeys the list is missing; a new one sends the loop back to
walking.

Each turn (`Mover`, `explore/mover.py`):

1. look (`Device.observe`: screenshot + accessibility elements), once the screen has stopped
   changing: quick glances (elements only) watch it until two in a row agree, for at most
   three seconds, and only then is the screenshot taken, once (`explore/settle.py`). A page
   still loading, or a tip sliding in, would otherwise make the model decide about a screen
   already gone
2. the referee notes which code screens are showing (for coverage; never shown to the model)
3. ask the model for one `Turn`: what this screen is, journey state, list changes, one
   action. The prompt comes in two parts: what rarely changes (the app, the journey list)
   first, so repeated moves read it from the cache, then the screen and recent moves. While
   looking around freely, the agent is also shown its own names for the screens it has
   already been to, so it goes somewhere new
4. apply list changes to the book (live)
5. hand the action to the `Executor`, which asks the `Guard`, reads the screen once more
   (the model's answer is seconds old), asks the guard again, and only then touches the device
6. save the screenshot as the journey's next shot; log the step

The agent never touches the phone directly. `Executor` is the only caller of the device's
input methods, and it always asks the guard first.

Three habits keep the walk honest:

- **Look back first.** Each turn the model judges its own previous action against the new
  screen (worked, partly, did not). That verdict is what it remembers, and two misses in a
  row earn it a nudge to change course.
- **"Completed" is a claim** (`explore/verifier.py`). A separate call sees only the journey
  and the last screenshots, not the agent's reasoning, and decides whether the result is
  really shown, judged as the person who wanted the journey would: the main result counts,
  any one part of an "or" goal is enough, and an action the app visibly accepted counts
  even if it finishes out of sight. Unconfirmed, the journey is "unverified". A person can
  overrule it; `journey score` still judges the check by its own decision. The check runs beside the walk
  (`explore/second_look.py`): the explorer starts the next journey at once, and the run
  ends only when every check has come back.
- **Every stop has a reason.** A walk that does not finish records what stopped it: sign-in,
  payment, publishing, the guard, missing data, not offered, the move budget, an
  interruption.

### The app outranks the web

When the explorer corrects a journey from what the app showed, the reason is kept on the
journey (`app_note`), along with anything that has to be set first (`needs_first`). From
then on, and for any journey walked to its result, the book lets research add sources,
sightings and importance but not reword the journey, change its scope or remove it
(`Book._update`, `Book._remove`). Later research is shown those journeys marked "checked in
the app" and told to treat them as facts, so a second run on the same app starts from what
the first one learned.

## The stop rule

Both loops stop by `journey.stopping.QuietWindow`: two minutes since the last new thing
**and** at least one whole attempt started and finished since. For research the new thing
is a journey; for exploration, a journey or a kind of screen not seen before in the run
(`uitree.structure`: which controls and ids are on screen, ignoring texts, so two articles
are one kind and the settings another; no model and no source map are involved). The second half matters
because one model call can take longer than the window; without it, a slow call would end
the loop before anything had a chance to find more. The clock is injected, so the rule is
tested without waiting.

The explorer applies the rule to looking around, after the listed journeys are walked: it
never abandons journeys it has not tried. Two safety valves exist and are named as such
(a per-journey move budget, a cap on research rounds); they are not goals.

## The dashboard page

The page is plain modules in `live/web/`, with no build step and no dependencies:

- `format.js`: text helpers (escaping, times, plurals). Pure.
- `model.js`: turns the state the server sends into what the page shows: groups, filters,
  counts, the headline. Pure.
- `render.js`: turns that into HTML strings. Pure.
- `pages.js`: the full pages: one journey, the builder, the scorecard. Pure. It knows no
  module: the state carries the list of modules and their results, all in one shape.
- `app.js`: the only part that touches the document or the network (polling, clicks, the
  screenshot viewer).

`live/page.py` joins them into the one page the server sends and the report embeds. Because
all but one of these files are pure functions, `node --test tests/web` checks them without a
browser, and `pytest` runs those tests too when Node is installed.

## Lessons: what a run says about journey

`lessons/` closes the loop from a run back to journey's own design, with a person in it.

1. `signals.collect` reads the step log, the journey list and the change log and counts
   plain facts: guard refusals, moves held back because the screen changed, moves that
   missed, unconfirmed "done" claims, walks that ran out of moves, research the app
   contradicted, quotes not found on their page.
2. `reflect` gives those facts to a model and asks what journey should do differently. A
   suggestion is kept only if it cites a signal that exists and names a known area. Code
   sets the confidence from the counts, not from the model's tone.
3. A lesson must be general: a change that helps on any app, on Android and iOS. The
   model is told so and must say why the change holds beyond this app (`beyond`). Code
   does not take its word: a suggestion whose title or proposal names the tested app (its
   name, package or bundle id), or that gives no such reason, is left out and reported,
   never filed. The app may appear in the "problem", as the example.
4. `LessonBook` files it in `lessons.json`. The same lesson raised by a later run adds a
   sighting to the one on file rather than a second entry, and the record counts the
   different apps that raised it: one app is where a lesson starts, a second app is the
   evidence that it is general. A lesson seen in one app is shown as such, not hidden.
5. A person accepts or rejects it. Accepted lessons are implemented by hand.

There is deliberately no path from a lesson to a prompt or a guard rule at run time. A
model that could loosen its own guard by "learning" would undo the reason the guard is code.

## Parts and how to split them

journey is one repository, but it is built from parts that each have one job and a short,
written list of what they may use. `tests/test_architecture.py` holds that list (`ALLOWED`)
and fails when a part imports anything else, or when two parts would depend on each other.
So any part can be lifted into a repository of its own with exactly the parts it lists.

| Part | Folder | Its job | Uses | Stands alone? |
|---|---|---|---|---|
| Screen types | `screen.py` | what is on a phone screen, as plain data | nothing | shared |
| Journey list | `book/`, `workspace.py`, `catalog.py`, `errors.py` | the list, its rules, where it is saved, the known apps | itself | the shared kernel |
| Safety guard | `safety/` | may this action touch the phone? | `screen` | **yes**, with `screen.py` |
| Research | `research/` | journeys from public information, quotes checked, "found N of about M" | kernel, `llm`, `stopping` | **yes**, with the kernel and `llm` |
| Source | `source/` | screens and paths from Android and iOS source code, with scope | `catalog`, `errors` | **yes** |
| Coverage | `coverage/` | screens reached and paths taken, against the source map | `source` | with `source` |
| Explorer | `explore/` | an agent walks each journey; the second look checks "done" | kernel, `device`, `llm`, `safety`, `screen`, `stopping` | the core of journey |
| Scoring | `score.py` | precision, recall and second-look agreement against an answer key | `book` | **yes**, with the kernel |
| Module contract | `module.py` | what every module is given and gives back | `screen`, `llm` | shared by the modules |
| Screen reader | `screenreader/` | what is read out on a screen, what is wrong with it, the reading order, a journey walked by ear | `screen`, `llm`, `module` | **yes**, with those |
| Colours | `colors/` | measured text contrast, colour-vision views, a model's review of one screenshot | `screen`, `llm`, `module` | **yes**, with those |
| Layout | `layout/` | does a screen still fit with the largest text | `screen`, `llm`, `module` | **yes**, with those |
| Words | `words/` | a model's review of the app's own words | `screen`, `llm`, `module` | **yes**, with those |
| Localization | `localization/` | is a screen properly shown in another language | `screen`, `llm`, `module` | **yes**, with those |
| Keys | `keys/` | can each step be done with a keyboard or a switch | `screen`, `module` | **yes**, with those |
| Motion | `motion/` | does a screen move by itself or show messages that vanish | `screen`, `module` | **yes**, with those |
| Scorecard | `scorecard/` | findings laid against the WCAG 2.2 rules | nothing | **yes**, alone |
| Module list | `modules.py` | every module, and how one is picked by name | the modules | no: it is the list |
| Builder | `builder.py` | runs the picked modules: finds or asks for each walk, files results in `results.json` | kernel, `explore`, `module`, `scorecard` | no |
| Lessons | `lessons/` | counted facts from a run, suggested changes for a person | `book`, `llm` | with the kernel and `llm` |
| Phone | `device/` | reading the screen and touching it (adb today) | `screen`, `errors` | **yes** |
| Models | `llm/` | one structured answer per request (Claude plan or API) | `errors`, `imaging` | **yes** |
| Views | `live/`, `report.py` | dashboard, terminal view, the run report (read only) | the other parts' records | no |
| Program | `pipeline.py`, `cli.py`, `doctor.py`, `config.py` | builds the real tools and runs the stages | everything | no |

To split a part out:

1. Copy its folder and every part its `ALLOWED` entry lists (and what those list). The
   guard, for example, is `safety/` plus `screen.py`.
2. Rename the imports (`journey.safety` to the new package's name); nothing else in the
   code refers to journey.
3. Take its tests (`tests/test_<part>.py`) and the fakes they use from `tests/fakes.py`;
   tests use fakes, never the network, a model or a phone.
4. Keep the Apache-2.0 `LICENSE` and the `NOTICE` file with the credit, and a citation file
   pointing back to journey.
5. In journey, depend on the new package instead and delete the copy; the rule in
   `ALLOWED` stays, now pointing at the package.

Adding an import between parts is a design decision: change `ALLOWED` in the same commit,
on purpose, so the map above stays true.

## Modules and the builder

A module is one capability, in a package of its own: `screenreader` (two modules: the
replay and the walk by ear), `colors`, `layout`, `keys`, `motion`, `words`,
`localization`. [docs/MODULES.md](MODULES.md) is the guide to the contract and to writing
one; this section says how the pieces fit.

```
            journey.module            the contract: Walked / Shot in, Result out
           /      |       \
   screenreader  colors  ...           each module: knows the contract, nothing else
           \      |       /
            journey.modules           the one list of them; a pick is "colours:dark"
                  |
   cli ---- pipeline.build ---- journey.builder ---- results.json ---- dashboard
                  |                    |
          walk_for_modules      finds the saved walk each pick needs,
          (drives the phone)    hands it to the module, files the result
```

- **One contract** (`module.py`). Every module is given the same input, a `Walked` (one
  journey as it was walked) or a `Shot` (one screenshot), and gives back the same output,
  a `Result` (verdict, summary, findings). So whatever runs modules needs to know nothing
  about any of them.
- **Modules know nothing of each other** or of the rest of journey: only the contract, the
  screen types and, where one uses a model, the model interface. None touches a phone, the
  journey list or the explorer (`test_every_module_stands_alone`).
- **The builder knows no module** (`builder.py`). It is handed picks, works out which
  walks they need, finds each walk's saved material or asks a `Walker` to make it, calls
  `judge`, and stores what comes back. Only the picked modules run; a result is replaced
  only by running that pick again (`test_the_builder_and_the_dashboard_know_no_module`).
- **The dashboard knows no module** either. The state carries the list of modules (handed
  in by `journey serve`) and the results, all in one shape; `pages.js` renders any of
  them. Its builder panel writes the command to copy and starts nothing.
- **The scorecard knows the rules, not the modules.** Each module names the WCAG rules its
  kinds of finding bear on; `scorecard.build` lays findings against them.

Three things in the rest of journey make this possible, and none of them knows what it is
used for:

- Every move saves, next to its screenshot, the screen's elements (`shots/0001.json`) and
  the element that was used (`kind`, `target` in the step log), so a journey can be
  judged again and again without a phone.
- A walk can be given a `ScreenView` (`explore/view.py`): how the agent perceives each
  screen. The default is sight. The screen-reader module's `ByEar` gives it only what a
  screen reader says and no picture; the explorer just asks the view to describe the
  screen.
- A walk can be given probes: functions that look at each kind of screen seen for the
  first time (the motion module's), whose findings are saved beside the screenshot. A
  probe is handed a way to look and nothing else, so it cannot act on the phone or get
  round the guard.

Walks made for modules (`pipeline.walk_for_modules`) run on a scratch copy of the journey
list under `walks/<walk>/`, with the list fixed (nothing is added) and no free
exploration; how each journey ended is kept with the run (`walk.json`). Phone settings
(text size, dark mode, the app's language) are set through `device/conditions.py`, which
always puts them back. Every walk, ordinary or made for a module, starts from the
emulator snapshot that is set (`--snapshot`, the app's own in `apps.toml`, or
`JOURNEY_SNAPSHOT`), so walks are comparable and leave nothing behind.

**Replay.** A walk that sees a journey another way does not work the route out again.
The builder hands the walker the plain walk of each journey; `pipeline.recipes` turns it
into a recipe (each move: the screen it was made on, the control, what was typed), and
the explorer's `Replayer` (`explore/replay.py`) is asked before the model on every
move. It answers only when the screen in front is the same kind of screen and the
control can be found again without its words (the matching in `safety/known.py`);
otherwise the model decides that move, and the replay picks up when the screens match
again. A replayed move goes to the executor like any other, so the guard checks it; a
replayed walk ends in "completed" only on a screen of the kind the plain walk ended
on, and then gets the second look as always. Replay never decides that a journey
worked; it only gets there without paying for each step. The plain walk itself and the
walk by ear are never replayed.

A walk in another language gets a stricter guard (`safety/known.py`): the guard goes by
words and cannot read them there, so only controls the plain walk already pressed may be
pressed, matched by what does not change with the language. [SAFETY.md](SAFETY.md) has
the rule and its limit.

The same rule as everywhere else: code measures and compares, the model only perceives.

- Screen reader: code builds what is read out and flags what is certain (a control with no
  name, an order that goes back up the screen). The model, given only that text, picks a
  stop; code compares the pick with the control the walk used and sets the verdict.
- Colours, layout, words, localization: code measures or finds what is certain (contrast
  from pixels, text past the screen's edge, a placeholder shown raw) and
  renders the colour-vision views with published matrices. The model looks, reports, and
  says how serious each finding is; code sets the verdict from the measurements and that
  seriousness. What code can only suspect (two overlapping boxes, a text that did not
  change from the first language) is handed to the model as a place to look, never
  counted by itself.
- Keys, motion, scorecard: code only.
- A walk that was stopped, ran out of moves or never started is "not checked", never a
  failure: it says nothing about the app. A walk that journey's own guard stopped is not
  held against the app either; the screens it did reach are still judged.

## Decisions worth knowing

- **The model's output is data to validate, not text to trust.** Every answer is held to a
  JSON schema by the CLI and then parsed again into bounded types (`JourneyOp.parse`,
  `Turn.parse`). Journey names end up in an HTML page; the dashboard escapes everything
  and the report escapes `</` inside its embedded JSON.
- **Safety is code, not instruction.** The prompt asks the agent to behave; the guard makes
  it impossible not to. A refusal is an ordinary result the agent reads on its next turn.
- **Measurement is kept away from the thing measured.** The explorer's model never sees the
  source map or the referee's readings.
- **Injected clocks and sleeps everywhere time matters.** Stop rules, pacing and timestamps
  are deterministic in tests.
- **No required runtime dependencies.** The standard library, plus three tools the job
  needs anyway (`claude`, `adb`, `git`). One optional extra (`fast`) buys speed and is
  never needed for correctness. Dev tools are ruff, mypy (strict) and pytest.
- **Every step is timed.** The step log records how long looking, deciding and acting took,
  so "where does the time go" is answered from data.
- **The dashboard asks cheaply.** Its state answer carries a fingerprint of the files
  behind it; an unchanged state is answered with an empty "not modified", coverage is
  worked out once per new step, and the page checks less often when nothing is running.
- **Prompts are versioned modules** (`research/prompts.py`, `explore/prompts.py`); each run
  records the version that produced it.
