# Architecture

How journey is put together, for someone who wants to change it or take a part of it.
What journey does, from the outside, is in [How it works](HOW_IT_WORKS.md); each part's
own README (linked in the table below) says what that part takes in and gives back.

- [The idea in one paragraph](#the-idea-in-one-paragraph)
- [Ports and adapters](#ports-and-adapters)
- [The book](#the-book)
- [The three stages](#the-three-stages)
- [The stop rule](#the-stop-rule)
- [Lessons](#lessons)
- [Parts and how to split them](#parts-and-how-to-split-them)
- [Modules and the builder](#modules-and-the-builder)
- [Decisions worth knowing](#decisions-worth-knowing)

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
| `journey_core.llm.LLM` | one structured answer for a request (optionally with web tools or screenshots) | `ClaudeCodeLLM`: headless Claude Code on a Claude plan (default); `AnthropicAPILLM`: the Anthropic API, opt-in with `JOURNEY_BACKEND=api` |
| `journey_walker.device.Device` | look at the screen, say which code screens are in front, as plain data; perform raw input | `AndroidDevice` (`journey_walker/device/android/`): adb, nothing installed on the device |

`pipeline.py` is the composition root: the only module that constructs real adapters. The
tests construct fakes instead (`journey_core/testing.py`: a scripted model, a hand-moved clock, a
phone that is a small state machine), so the whole pipeline runs in milliseconds with no
network, no emulator and no model.

The device adapter reads its own output. The Android adapter turns UiAutomator XML into
elements (`journey_walker/device/android/uitree.py`) and `dumpsys` into the names of the code screens in
front (`journey_walker/device/android/showing.py`) before anything leaves it, so the explorer imports the
port only and never a platform's parser; a test fails if it imports `device/android/`. A
walk's settings are named by what they mean (`journey_walker/device/conditions.py`: text scale, theme,
one app's language), and each adapter knows how its phone sets them
(`journey_walker/device/android/settings.py`: `settings put`, `cmd uimode`, `cmd locale`).

Inside the Android adapter the element tree is read through a third small interface,
`TreeReader`: plain `uiautomator dump`, or a helper that keeps one connection open on the
device and is several times faster. The fast one is optional; if it dies mid-run (an
emulator snapshot load kills it) it reconnects once and then hands over to the plain one.

The boundaries on this page are checked, not just described: `tests/test_architecture.py`
reads every import in this repository and fails when anything but `pipeline.py` picks a
real tool, when the dashboard imports more than each stage's records, or when a part uses
one it is not listed for. The rules about research, the explorer and the guard (research
never reads the source, the explorer never sees the source map) are checked by the same
kind of test in their own repositories.

iOS is source-count only today: research and the source reader work for iOS, and nothing
walks an iOS app. Adding iOS driving means one new `Device` adapter in `device/ios/` (empty
today, with a README saying what it would bring). Adding another model provider means one
new `LLM` adapter. Neither touches research, exploration or the book.

## The book

`journey_core.book` is the heart of the system and has no I/O in its rules:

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

## The three stages

Each stage has its own README with a diagram; this is what matters about how they are
built.

**Research** ([README](https://github.com/msr2604/mobile-journey-finder/blob/main/src/journey_finder/README.md)). `Researcher` runs rounds. A
round sends a few probes at once, each from one lens (the product's purpose, everyday
tasks, settings, what users say...), with web search and fetch. A probe sees the list so
far and returns only its changes, which land in the book the moment it finishes. After a
round one tidy-up call merges duplicates; it may update and remove, never add. Two things
make the list checkable: every source carries the exact words that support the journey,
and code fetches the page and looks for them; and every probe reports which listed
journeys it found, which gives "found N of an estimated M" (Chao1). Research is kept off
source-code and translation hosts (an app's strings are its code too): the model may not fetch a page there, the quote check never opens one,
and they are left out of search results too: on the Anthropic API through the search
tool's `blocked_domains`, on the Claude plan through a hook of journey's own
([SAFETY.md](SAFETY.md#the-model-call)). How people use a product is a different question from
how it is built.

**Source** ([mobile-screen-graph](https://github.com/msr2604/mobile-screen-graph)). Code is read without building it:
regex-level, no toolchain, seconds on a large repository. Each UI toolkit has its own
reader in its own package (`android/`, `ios/`, `flutter/`, `react_native/` in that
repository), all giving the same four things (`ToolkitReader`: screens, paths,
the start screen, a screen's own words); the app's framework in the catalog picks which
run, and the analyzer puts what they found together. The source comes from a folder
or a shallow clone of any git address, with the person's own git sign-in; git is never left
at a password prompt, and tokens in URLs are masked. The source never reaches a model.
What is counted and the blind spots: [Coverage](COVERAGE.md).

**Explore** ([README](https://github.com/msr2604/mobile-journey-walker/blob/main/src/journey_walker/explore/README.md), with the diagram of one move).
Before the first journey the explorer gets the app ready: past welcome pages and tips,
within a small move budget that belongs to no journey. Then one loop with two modes:
*walking* the most important journey not yet walked, and, when none is left, *looking
around* for journeys the list is missing. One move:

1. look, once the screen has stopped changing (quick glances until two agree, at most
   three seconds; then one screenshot). Two glances agree when the structure is the same
   (`journey_walker/explore/alike.py`): a countdown that ticks or a marker that moves in a small area
   does not keep a live screen from coming to rest
2. the referee notes which code screens are showing (for coverage; never shown to the model)
3. ask the replayer, then the model, for one action; the prompt's stable part (the app,
   the list) comes first so repeated moves read it from the cache
4. apply any list changes to the book
5. the `Executor` asks the `Guard`, reads the screen once more (the answer is seconds
   old), asks again, and only then touches the device
6. save the screenshot, the screen's elements and the move

Three habits keep a walk honest. The model judges its own previous action against the new
screen, and two misses in a row earn it a nudge; a control whose press changed nothing is
not pressed again on that screen (`no_effect.py`). "Completed" is a claim: a separate call
sees only the journey and the last screenshots and decides whether the result is shown.
The walk waits for it, so an agent that stopped one step early (a message still covering
the result) is told why and gets 3 more moves to show it, once. And every walk that stops
short records what stopped it: one reason from a fixed set (`book.Stopped`: the guard,
another app took over, missing data, a precondition not met, the feature not found, no
progress, the move budget, an app error...) and a sentence on what exactly. "other" is
kept for what none fits, always with that sentence, and the views and lessons count it. Before the walks, the agent looks in Settings and the
overflow menus, changing nothing, for journeys research could not find on the web.

**The app outranks the web.** When the explorer corrects a journey from what the app
showed, the reason is kept (`app_note`). From then on the book lets research add sources
and sightings to that journey but not reword it, change its scope or remove it, so a
second run starts from what the first one learned.

## The stop rule

Both loops stop by `journey_core.stopping.QuietWindow`: two minutes since the last new thing
**and** at least one whole attempt started and finished since. For research the new thing
is a journey; for exploration, a journey or a kind of screen not seen before in the run
(`screen.structure`: which controls and ids are on screen, ignoring texts, so two articles
are one kind and the settings another; no model and no source map are involved). The second half matters
because one model call can take longer than the window; without it, a slow call would end
the loop before anything had a chance to find more. The clock is injected, so the rule is
tested without waiting.

The explorer applies the rule to looking around, after the listed journeys are walked: it
never abandons journeys it has not tried. Two safety valves exist and are named as such
(a per-journey move budget, a cap on research rounds); they are not goals.

## Lessons

`lessons/` closes the loop from a run back to journey's own design, with a person in it.

1. `signals.collect` reads the step log, the journey list and the change log and counts
   plain facts: guard refusals, moves held back because the screen changed, moves that
   missed, presses made again on a control whose press changed nothing, unconfirmed
   "done" claims, walks that ran out of moves, research the app contradicted, quotes not found on their page, cited sources on source-code hosts that
   were never opened (counted apart, never as "not found"), a phone slow to read its
   screen.
2. `reflect` gives those facts to a model and asks what journey should do differently. A
   suggestion is kept only if it cites a signal that exists and names a known area. Code
   sets the confidence from the counts, not from the model's tone.
3. A lesson must be general: a change that helps on any app, on Android and iOS. The
   model is told so and must say why the change holds beyond this app (`beyond`). Code
   does not take its word: a suggestion whose title or proposal names the tested app (its
   name, package or bundle id), or that gives no such reason, is left out and reported,
   never filed. The app may appear in the "problem", as the example.
4. `LessonBook` files it in `lessons.json`. The same lesson raised by a later run adds a
   sighting to the one on file rather than a second entry (one run counts once, however
   often it is reflected on; a different proposal after a person decided is a lesson of
   its own), and the record counts the
   different apps that raised it: one app is where a lesson starts, a second app is the
   evidence that it is general. A lesson seen in one app is shown as such, not hidden.
5. A person accepts or rejects it. Accepted lessons are implemented by hand.

There is deliberately no path from a lesson to a prompt or a guard rule at run time. A
model that could loosen its own guard by "learning" would undo the reason the guard is code.

## Parts and how to split them

```mermaid
flowchart TB
    subgraph program["The program"]
        cli["cli · pipeline · doctor"]
        views["live (dashboard) · report"]
    end
    subgraph stages["Stages and the builder"]
        research["research"]
        explore["explore"]
        source["source"]
        coverage["coverage"]
        lessons["lessons"]
        score["score"]
        builder["builder<br/>runs the picked modules"]
    end
    subgraph mods["Modules (each stands alone)"]
        contract["module<br/>the contract"]
        each["screenreader · colors · layout · keys<br/>motion · words · localization"]
        scorecard["scorecard"]
    end
    subgraph tools["Tools behind interfaces"]
        llm["llm<br/>Claude plan or API"]
        device["device<br/>adb today"]
        safety["safety<br/>the guard"]
    end
    subgraph kernel["Shared"]
        book["book<br/>the journey list"]
        screen["screen<br/>screen types"]
        platform["platform<br/>Android, iOS profiles"]
        stopping["stopping"]
    end
    cli --> views & research & explore & source & lessons & score & builder
    views --> book & coverage
    research --> llm & book & stopping
    explore --> llm & device & safety & book & stopping & platform
    coverage --> source & screen
    lessons --> llm & book
    score --> book
    builder --> contract & scorecard & book & platform
    cli --> each
    each --> contract
    each -. colors, screenreader .-> platform
    contract --> llm & screen & platform
    device --> screen & platform
    safety --> screen & platform
    platform --> screen
```

journey is built from parts that each have one job and a short, written list of what they
may use. Most of them now live in packages of their own, each runnable alone with the same
folder layout as its input and output:

| Package | Holds | Run it alone |
|---|---|---|
| [mobile-journey-core](https://github.com/msr2604/mobile-journey-core) | screen types, platform profiles, models, the journey list, the folder layout, a walk's step log | a library |
| [mobile-journey-finder](https://github.com/msr2604/mobile-journey-finder) | research (stage 1) | `journey-finder app.toml` |
| [mobile-screen-graph](https://github.com/msr2604/mobile-screen-graph) | screens and paths from source (stage 2) | `screen-graph <repo>` |
| [mobile-journey-walker](https://github.com/msr2604/mobile-journey-walker) | the explorer, the phone, the guard (stage 3) | `journey-walker <folder> --app app.toml` |
| [mobile-a11y-lens](https://github.com/msr2604/mobile-a11y-lens) | the module contract and the seven modules | `a11y-lens shot screen.png` |
| mobile-journeys (this repository) | the program, the dashboard, coverage, the builder, scoring, lessons, telemetry | `journey` |

`tests/test_architecture.py` holds the map of who may use whom (`ALLOWED`) for the parts
in this repository: a part they use keeps its name in it wherever it lives
(`journey_core.screen` is the part `screen`), and the test fails when a part imports
anything else, or when two parts would depend on each other. Rules about a package's
insides are checked in its own repository.

| Part | Folder | Its job | Uses | Lives in |
|---|---|---|---|---|
| Screen types | `screen.py` | what is on a phone screen, as plain data | nothing | [core](https://github.com/msr2604/mobile-journey-core) |
| Platform profiles | `platform/` | what differs from Android to iOS: own ids and short ids, system and permission packages, dialog ids, scrolling and control kinds, touch target, the back button; each UI toolkit's habits | `screen` | [core](https://github.com/msr2604/mobile-journey-core) |
| Journey list | `book/`, `workspace.py`, `catalog.py`, `errors.py` | the list, its rules, where it is saved (only `workspace.py` knows the folder layout), the known apps | itself | [core](https://github.com/msr2604/mobile-journey-core) (the list of known apps stays in journey) |
| Safety guard | `safety/` | may this action touch the phone? | `screen`, `platform` | [walker](https://github.com/msr2604/mobile-journey-walker) |
| Research | `research/` | journeys from public information, quotes checked, "found N of about M" | kernel, `llm`, `stopping` | [finder](https://github.com/msr2604/mobile-journey-finder) |
| Source | `source.py` | screens and paths from source code, with scope, counted by the [mobile-screen-graph](https://github.com/msr2604/mobile-screen-graph) package; `source.py` is the only door to it | `catalog`, `errors` | [screen-graph](https://github.com/msr2604/mobile-screen-graph) (through `source.py`) |
| Coverage | `coverage/` | screens reached and paths taken, against the source map | `source`, `screen` | journey |
| Explorer | `explore/` | an agent walks each journey; the second look checks "done" | kernel, `device`, `llm`, `platform`, `safety`, `screen`, `stopping` | [walker](https://github.com/msr2604/mobile-journey-walker) (its step log, `record`, is in core) |
| Scoring | `score.py` | precision, recall and second-look agreement against an answer key | `book` | journey |
| Module contract | `module.py` | what every module is given and gives back (`Tools` carries the platform's profile) | `screen`, `llm`, `platform` | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Screen reader | `screenreader/` | what is read out on a screen, what is wrong with it, the reading order, a journey walked by ear | `screen`, `llm`, `module`, `platform` | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Colours | `colors/` | measured text contrast, colour-vision views, a model's review of one screenshot | `screen`, `llm`, `module`, `platform` | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Layout | `layout/` | does a screen still fit with the largest text | `screen`, `llm`, `module` | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Words | `words/` | a model's review of the app's own words | `screen`, `llm`, `module` | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Localization | `localization/` | is a screen properly shown in another language | `screen`, `llm`, `module` | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Keys | `keys/` | can each step be done with a keyboard | `screen`, `module` | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Motion | `motion/` | does a screen move by itself or show messages that vanish | `screen`, `module` | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Scorecard | `scorecard/` | findings laid against the WCAG 2.2 rules | nothing | journey |
| Module list | `modules.py` | every module, and how one is picked by name | the modules | [a11y-lens](https://github.com/msr2604/mobile-a11y-lens) |
| Builder | `builder/` | runs the picked modules: finds or asks for each walk, files results in `results.json` | kernel, `explore`, `module`, `platform`, `scorecard` | journey |
| Activity | `activity.py` | what a running command is doing, written by the command itself: its steps, the step in hand, how it ended (`activity.json`). It is alive for as long as it holds the lock next to it (`activity.lock`), so a command that was killed is never taken for one that runs | `book`, `errors`, `workspace` | journey |
| Lessons | `lessons/` | counted facts from a run, suggested changes for a person | `book`, `llm` | journey |
| Telemetry | `telemetry/` | what journey records of its own use: versioned events built from an allowlist, a local file, OpenTelemetry JSON sent only to an endpoint the person sets. It is handed plain facts by `cli.py` and `pipeline.py` and reads no record itself | `workspace` | journey |
| Phone | `device/` | the `Device` port and the conditions a walk is made under; one adapter a platform (`android/`, `ios/` empty) | `screen`, `errors`, `platform` (an adapter reads its platform's profile) | [walker](https://github.com/msr2604/mobile-journey-walker) |
| Models | `llm/` | one structured answer per request (Claude plan or API) | `errors`, `imaging` | [core](https://github.com/msr2604/mobile-journey-core) |
| Views | `live/`, `report.py` | dashboard, terminal view, the run report (read only) | the other parts' records | journey |
| Program | `pipeline.py`, `cli.py`, `doctor.py`, `config.py` | builds the real tools and runs the stages | everything | journey |

To split another part out, do what was done for the packages above: copy the part and
rename its imports, take its tests (stand-ins come from `journey_core.testing`), keep the
Apache-2.0 `LICENSE`, the `NOTICE` and a citation file, then depend on the new package in
journey, delete the copy, and add the package to `SISTERS` in the architecture test.

Adding an import between parts is a design decision: change `ALLOWED` in the same commit,
on purpose, so the map above stays true.

Inside a part the same holds between files: a name that starts with an underscore belongs
to the file that defines it, and a test fails when another file imports it or reaches it
through its module. What two files share is made public (the colour measures share
`a11y_lens/colors/pixels.py`; every module parses what its model saw with `module.parse_seen`).
Each part says what it takes in, gives back and depends on: in its README, or, for a part
that is one file (`score.py`, `activity.py`, `source.py`), in its docstring;
`tests/test_docs.py` checks both.

## Modules and the builder

A module is one question about a walked journey, in a package of its own.
[Writing a module](WRITING_A_MODULE.md) has the contract; this is how the pieces fit.

```
            a11y_lens.module          the contract: Walked / Shot in, Result out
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

- **Modules know nothing of each other**, nor a phone, the journey list or the explorer.
- **The builder knows no module.** It is handed picks, finds each walk's saved material or
  asks a `Walker` to make it, calls `judge`, and stores what comes back. Inside
  `builder/`: which walks are needed (`plan.py`), which saved walk is judged (`saved.py`,
  `steps.py`), the build (`judging.py`), the results file (`results.py`) and the
  scorecard's evidence (`findings.py`).
- **The dashboard knows no module.** Its state carries the list of modules and the
  results, all in one shape. Its builder page writes a command and starts nothing.
- **The scorecard knows the rules, not the modules.** Each module names the WCAG rules its
  findings bear on.

Three things in the rest of journey make this possible, and none knows what it is used for:
every move saves the screen's elements and the control that was used, so a journey can be
judged again without a phone; a walk can be given a `ScreenView` (how the agent perceives:
by sight, or by ear); and a walk can be given probes that look at each new screen and
cannot touch the phone.

**One walk, one second pass.** The light walk only walks. A second pass (`walks/capture/`)
follows its saved moves and is given `Variant`s (`journey_walker/explore/view.py`): other ways to show a
screen for a moment (dark mode, larger text, another language). The first time it reaches
a screen, it shows it under each variant, saves the picture and the elements next to the
step's own, and puts the phone back; nothing is pressed meanwhile. The builder then reads
"the journey in dark mode" out of those pictures (`builder/saved.py`), so no journey
is walked for a setting, and none in a language the guard cannot read
([Safety](SAFETY.md)).

"The same screen" means the same frame (`PlatformProfile.frame_of`): the ids the app itself gave
its controls, without what a web page inside it shows. Each picture records whether the
variant showed the same frame; one that did not is never judged. When a screen is gone
after it was photographed, code presses nothing: the agent is told and decides (it may
have been a menu the switch closed, or a message that went away by itself). Once one
picture shows another screen, no further setting is switched for it; and when what a named
control opened (a menu, a contents panel) closed back to the screen it was opened on, what
that control opens is not photographed again in the walk, on any screen. What a switch took
off the top of a screen, leaving the screen beneath, is remembered by its own ids, so a find
bar is not photographed again after the next move inside it. After the
pictures, the look before the next move waits longer for the redrawn screen to come to
rest (`RESTORED_SETTLE_S`). A way of
seeing with no picture of a journey's screens is "not checked"; the light screens are
never judged in its place. And code checks that a setting took: the theme of the dark
pictures is measured, and at the largest text the two saved screens say whether any text
grew.

A walk made for modules runs on a scratch copy of the journey list under `walks/<walk>/`,
starts from the emulator snapshot that is set, and puts back every phone setting it
changes. The second pass **replays** the saved walk's moves (`journey_walker/explore/replay.py`): a move
is replayed only on the same frame, on a control found again without its words; elsewhere
the model decides. A replayed move goes through the guard like any other. After the model
stepped in, the replay finds its place again from the screen in front: the screen of one
of the next few moves means the moves before it are done or were not needed (a tip that
did not show); the screen the last move was made on means that move did not hold, and
nothing is skipped. A move that did not reach the phone stays the move in hand, and a
move the model may just have made itself is not made again unless the control shows it
was not (a switch that is still off).

The rule everywhere: **code measures and compares, the model only perceives.** The model
picks an item by ear or reports what it sees and how serious it is; code compares, measures
and sets the verdict. A walk that was stopped, ran out of moves or never started is "not
checked", never a failure.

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
- **Prompts are versioned modules** (`journey_finder/prompts.py`, `journey_walker/explore/prompts.py`); each run
  records the version that produced it.
