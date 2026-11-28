# mobile-journeys

*Created by Mayuresh Raut · [Apache-2.0](LICENSE) · [how to cite](#citing-journey)*

The project is **mobile-journeys**; the command you type is `journey`, and this page calls
the tool journey for short.

Give journey a mobile app. It works out what people use the app for, walks each of those
**user journeys** in the real app with an AI agent, and hands back a strip of screenshots
per journey, plus an honest number for how much of the app the walk covered.

Then you pick **modules** to run on the walked journeys. Each module answers one question
(could a blind person do this? does it work in dark mode? is it translated into French?)
and each stands alone: use one, several, or one on a single screenshot with no app at all.

![The journey dashboard during a walk of the Wikipedia app: progress, coverage, cost, the journey being walked with its screenshot strip, and a feed of what changed](docs/images/dashboard.png)

*The live dashboard while journey walks the Wikipedia app.*

**Contents:** [How it works](#how-it-works) · [Get started](#get-started) ·
[Commands](#commands) · [What you get](#what-you-get) · [Is the result right?](#is-the-result-right) ·
[Modules](#modules) · [Safety](#safety) · [Settings](#settings) · [Apps](#apps) · [Add your own app](#add-your-own-app) ·
[Troubleshooting](#troubleshooting) · [For developers](#for-developers) ·
[Glossary](#glossary) · [Citing journey](#citing-journey)

## How it works

journey has three stages. They share one **journey list**, and everything you see (the
dashboard, the terminal view, the report) is read from that list as it changes.

```mermaid
flowchart LR
    web["Public information<br/>store listing, help pages,<br/>release notes, reviews"] --> R["1 · Research<br/>what do people use<br/>the app for?"]
    R --> B[("The journey list<br/>goals, steps, sources,<br/>status, screenshots")]
    phone["The app on an<br/>Android emulator"] <--> E["3 · Explore<br/>an AI agent walks<br/>each journey"]
    B <--> E
    code["The app's<br/>source code"] --> S["2 · Source<br/>count screens<br/>and paths"]
    S --> C["Coverage<br/>N of M screens,<br/>K of L paths"]
    E -. which screens were showing .-> C
    B --> V["Dashboard · terminal ·<br/>report.html"]
    C --> V
```

1. **Research** reads only public information and thinks from the user's side: what
   brings someone to this app, and how do they move through it? The result is a ranked
   list of journeys, each with a goal, its steps, and the web pages that back it.
2. **Source** counts the app's screens and the paths between them in its source code
   (Android and iOS). This is a measuring stick only: the agent never sees it.
3. **Explore** has an AI agent use the app on an emulator the way a person would. It walks
   every journey, saves a screenshot of every screen on the way, and keeps the list true to
   the app: it adds journeys it finds, corrects ones that differ, and removes ones the app
   does not offer. What the app showed outranks what a web page said.

Both research and exploration stop by the same rule: **nothing new for two minutes.** For
research, new means a new journey. For exploration it also means a kind of screen not
seen before, so the agent keeps going while it still reaches new parts of the app.

### One move of the agent

Every action passes a **guard** written in code before it can touch the phone, and every
"done" gets a **second look** from a separate check that sees only the screenshots.

```mermaid
sequenceDiagram
    autonumber
    participant X as Explorer
    participant P as Phone
    participant M as Model (Claude)
    participant G as Guard (code)
    participant V as Second look
    X->>P: read the screen once it has stopped changing
    X->>M: the journey, recent moves, the screen and its screenshot
    M-->>X: what this screen is, how the journey stands, one action
    X->>G: may this action happen?
    alt allowed
        G-->>X: yes
        X->>P: tap, type, scroll, back
    else refused (pay, sign in, publish, ...)
        G-->>X: no, and why: the agent picks something else
    end
    X->>X: save the screenshot, log the move
    opt the agent says the journey is done
        X-)V: check the last screenshots (runs in the background)
        V--)X: confirmed, or "said done, not confirmed"
    end
```

### How a journey ends

```mermaid
stateDiagram-v2
    direction LR
    [*] --> to_walk: research or the agent adds it
    to_walk --> walking: the agent starts
    walking --> completed: done, and the second look agrees
    walking --> said_done_not_confirmed: done, but the screenshots do not show it
    walking --> stopped_at_a_safety_limit: the next step would pay, sign in or publish
    walking --> not_in_the_app: the app does not offer it
    walking --> not_finished: out of moves
    to_walk --> needs_sign_in: needs an account (left out of scope)
    to_walk --> removed: the agent learns it is not real
```

## Get started

### 1. What you need

- **Python 3.12 or newer**, and **git**
- **Android Studio**, for the SDK tools (`adb`) and the emulator
- **One way to reach Claude** (pick one):

| | Claude plan (default) | Anthropic API (opt-in) |
|---|---|---|
| For | anyone with a Claude Pro or Max plan | anyone with an API key, e.g. in CI or a lab |
| Set up | install [Claude Code](https://claude.com/claude-code), then run `claude auth login` | install with the `api` extra (below), set `ANTHROPIC_API_KEY` |
| Turn on | nothing to do | `export JOURNEY_BACKEND=api` |
| Billing | your plan's usage | per call, to the key's account |

Both send the same prompts and show the same "Model cost" on the dashboard. journey never
switches to the API by itself: on the default backend an API key in the environment is
removed before Claude Code starts, so nothing is billed by surprise.

### 2. Install journey

```bash
git clone https://github.com/msr2604/mobile-journeys && cd mobile-journeys
make setup                       # a .venv with journey and its dev tools
source .venv/bin/activate
pip install -e ".[fast]"         # recommended: reads the screen faster, sends smaller screenshots
pip install -e ".[api]"          # only if you use the Anthropic API
```

(Without cloning: `pipx install "git+https://github.com/msr2604/mobile-journeys"`.)

### 3. Get the emulator and the app ready

journey never installs apps and never signs in. You set the phone up once:

1. In Android Studio, create an emulator (any recent Pixel image) and start it.
2. Install the app on it, for example from the app's official release page or store, then
   check that `adb devices` lists the emulator. For an app that is not built in, add it to
   `apps.toml` first ([Add your own app](#add-your-own-app)).
3. Optional but recommended: save a clean starting point, so every run starts the same way
   (and journey may try local actions like "clear history" that the next run gets back):

```bash
adb emu avd snapshot save clean_wikipedia
```

### 4. Check and run

```bash
journey doctor                   # checks Claude, the emulator and git; says what to fix
journey serve                    # the live dashboard at http://127.0.0.1:8787 (leave it open)
journey run wikipedia --snapshot clean_wikipedia     # research, source, explore, report
```

A first run takes one to two hours, most of it the walk. You can watch it on the dashboard,
and stop it cleanly at any time with `journey stop wikipedia`.

## Commands

`APP` is an app id from `journey apps` (or its name or package): a built-in app or one of
yours from `apps.toml`. Add `--platform ios` where it applies.

| Command | What it does |
|---|---|
| `journey apps` | list the apps journey knows: built-in and yours |
| `journey doctor` | check that this machine is ready |
| `journey run APP [--snapshot NAME] [--rewalk] [--serial ID] [--source FOLDER]` | all three stages, then coverage and the report |
| `journey research APP` | stage 1: journeys from public information |
| `journey analyze APP [--platform ios] [--source FOLDER] [--version-tag V]` | stage 2: screens and paths from the source code (cloned, or a folder you name; with `--version-tag`, cloned at the tag for that app version) |
| `journey explore APP [--snapshot NAME] [--rewalk] [--serial ID]` | stage 3: the agent walks the journeys; `--rewalk` walks every journey again, not only new ones |
| `journey serve [--port 8787]` | the live dashboard |
| `journey status APP` / `journey watch APP` | the journey list in the terminal, once or live |
| `journey stop APP` | ask the running stage to stop after its current step |
| `journey report APP` | rebuild coverage and the report of the latest run |
| `journey score APP [--init] [--json]` | how right the run was, against an answer key you fill in |
| `journey modules [--json]` | list the modules: what each finds out and how to pick it |
| `journey build APP --with LIST [--journey ID] [--rewalk] [--no-walk] [--serial ID]` | run the modules you pick on the walked journeys; `LIST` is module names separated by commas (`reader,colours:dark,localization:fr`, or `all`) |
| `journey use MODULE --png FILE [--tree JSON] [--want TEXT] [--language CODE] [--json]` | one module on one screenshot from anywhere: no app, no walk, no phone |
| `journey scorecard APP [--json] [--save FILE]` | the accessibility findings against the WCAG 2.2 rules |
| `journey reflect APP` | suggest changes to journey itself from the latest run |
| `journey lessons [accept\|reject\|done ID --note "..."]` | read those suggestions and decide on them |

## What you get

Everything journey writes goes under `workspace/` (set `JOURNEY_HOME` to move it):

```
workspace/apps/wikipedia/android/
  book.json            the journey list (what the dashboard shows)
  events.jsonl         every change to the list, in order
  research/            the raw research answers, for audit
  source.json          screens and paths counted from the source code
  answer_key.json      your answer key, once you start one (journey score)
  results.json         what the modules said, per journey, and the scorecard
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

On the dashboard you see, live: how many journeys are walked and how each ended, coverage
(click "see which" for the screens), moves, time and model cost, the journey being walked
with its screenshot strip, and a feed of what changed. A picker shows earlier runs.

## Is the result right?

journey checks itself in three ways, and you can add a fourth:

- **Sources are checked.** Every researched journey cites pages with the exact words that
  support it, and code opens each page and looks for those words.
- **"Done" is checked.** A separate look at the last screenshots, without the agent's
  notes, decides whether the result is really shown. If not: "said done, not confirmed".
- **Completeness is estimated.** Every search that finds a journey is recorded, which gives
  "found N of about M journeys" rather than only "we stopped finding more".
- **Your answer key.** For the outside check, a person marks what is true:

```bash
journey score wikipedia --init   # writes answer_key.json: every journey, nothing decided
# fill in: real (is this something people do?), shown (for journeys called done: do the
# last screenshots show the result?), and the real journeys journey missed
journey score wikipedia          # precision, recall, and how often the second look agreed
```

Only what you decided is counted; running `--init` again after a new run adds the new
journeys and keeps your answers.

**Coverage** is measured by the phone, never by the model: which of the app's code screens
were really showing ([docs/COVERAGE.md](docs/COVERAGE.md)). Screens that need an account,
debug screens, and screens that only open after paying, donating or publishing are left
out of scope, each with a written reason.

## Modules

A **module** is one question about a walked journey. Each module lives in a package of its
own, knows no other module, and follows one small contract: it is handed a journey as it
was walked (or one screenshot) and gives back a verdict, a summary and findings. So you can
run one, several or all of them, and adding a module changes nothing else.

| Pick it as | What it finds out | Who it is for | The walk it judges |
|---|---|---|---|
| `reader` | **Screen reader, replayed.** Code builds what a screen reader says on each screen. At each step the model hears only that and picks; code compares its pick with the control the walk used. Also flags unnamed controls, vague names, small targets and a reading order that jumps | blind people | plain |
| `by-ear` | **Walked by ear.** The agent walks the journey again with no picture at all, only what a screen reader says, finding its own way | blind people | its own: `by-ear` |
| `keys` | **Keyboard and switch.** Can each control a step used take focus? Flags long presses and sideways swipes with no other way. Code only | people who cannot use touch | plain |
| `colours` | **Colour and contrast.** Code measures each text's contrast from the pixels and renders the screen for red-weak, green-weak, blue-weak and no-colour vision; the model reports what stops working | colour-blind and low-vision people | plain; also `colours:dark` and `colours:high-contrast` |
| `layout` | **Largest text.** With text at 200%: is anything cut off, clipped, overlapping or out of reach? | low-vision people | `large-text` |
| `motion` | **Motion and time.** Each new screen is watched without touching it: content that keeps moving with no pause, messages that vanish. Code only | slow readers, magnifier and screen-reader users | its own: `motion` (a coarser `motion:plain` needs no new walk) |
| `words` | **Plain words.** Code measures the reading level; the model judges only the app's own words for jargon, unclear buttons and errors | people with cognitive disabilities, second-language readers | plain |
| `localization:CODE` | **Localization.** With the app set to another language (`localization:fr`, `localization:ar`): is everything translated, does it fit, are dates and numbers right, is the screen mirrored for right-to-left languages? Code finds placeholders shown raw and texts that did not change | people who use the app in another language | `language=CODE` |

`journey modules` prints this list from the code, so it is always current.

### The builder: run what you pick

```bash
journey build wikipedia --with reader,keys,words           # three modules, every completed journey
journey build wikipedia --with colours,colours:dark        # the same module on two walks
journey build wikipedia --with localization:fr --journey ID   # one module, one journey
journey build wikipedia --with all                         # every module (not localization: it needs a language)
journey build wikipedia --with research,source,walk,reader # the three stages first, then a module

journey scorecard wikipedia                                # the WCAG 2.2 table; --save card.md, --json
```

What the builder does, in order:

1. **Works out the walks.** Modules judge what a walk saved. Most judge the *plain* walk
   (by sight, phone as it is). Some need a walk of their own: by ear, with the largest
   text, in dark mode, in another language.
2. **Reuses or makes each walk.** A walk saves every screenshot, every screen's elements
   and the control each step used, so one walk can be judged again and again with no phone.
   A walk that is missing is made on the emulator first; `--rewalk` makes them again;
   `--no-walk` never touches the phone (modules whose walk is missing say "not checked").
3. **Runs only the picked modules** and files each result under the pick's name. Running a
   module again replaces that one result and keeps the rest.

```mermaid
flowchart LR
    pick["you pick<br/>reader, colours:dark,<br/>localization:fr"] --> builder
    subgraph builder["builder"]
        walks["which walks?<br/>plain · dark · language=fr"] --> saved{"saved?"}
        saved -- no --> phone["walk it on the emulator<br/>(setting applied, then put back)"]
        saved -- yes --> material["one journey as walked:<br/>screens, pictures, steps"]
        phone --> material
    end
    material --> m1["reader"] & m2["colours"] & m3["localization"]
    m1 & m2 & m3 --> result["a verdict, a summary, findings"]
    result --> file["results.json · dashboard · scorecard"]
```

Walks made for modules run on a scratch copy of the journey list under `walks/<walk>/`, so
your real list, its statuses and its runs are never touched. Phone settings (text size,
dark mode, high-contrast text, the app's language) are set for the walk and always put
back.

### One module, one screenshot

Every module that can judge a single screen also works with no app, no walk and no phone:

```bash
journey use colours --png shot.png                                # contrast and colour vision
journey use reader --png shot.png --tree shot.json --want "my open tabs"
journey use localization --png shot.png --language fr
journey use keys --png shot.png --tree shot.json --json           # code only, no model
```

`--tree` is the screen's elements as a walk saves them (`shots/0001.json`). Modules that
read text or focus need it; modules that look at pixels do not.

### On the dashboard

Open a journey, then "Full details": its page shows what every module said about it. The
"pick modules" link opens the builder page: tick the modules you want and the page writes
the `journey build` command for you to copy. The dashboard is read-only: it shows results
and writes commands; it never starts a run.

### How a verdict is reached

Every module answers **passes**, **check**, **fails** or **not checked**, and every finding
is **blocks**, **serious**, **minor** or a **hint** (a place to look that counts for
nothing). The same rule as everywhere in journey: **code measures and compares, the model
perceives.** The model picks an item by ear, or reports what it sees in a picture and how
serious it is. Code does the rest: it compares the pick with what the walk did, measures
the contrast, and sets the verdict. A walk that was stopped, ran out of moves or never
started is "not checked", never a failure: it says nothing about the app.

The accessibility modules name the WCAG 2.2 rules their findings bear on, and the
scorecard lays every finding against those rules: fails, no problem found, or not checked.

Modules use the same model as the rest (Claude Opus 5.5) at medium effort
(`JOURNEY_ACCESS_EFFORT`). On Wikipedia a step by ear cost about $0.01, a screen's colour
or large-text review about $0.04, and a walk of one journey for a module one to two
minutes.

What this is not: a replacement for testing with people who use these tools every day, or
a statement that an app conforms to WCAG. A machine can show that a rule is broken; it
cannot show that a rule is met. The scorecard says "no problem found", never "passes".

### Write your own module

A module is one file that exposes a `Module`: its name, the walk it judges, and a function
from a walked journey to a result. [docs/MODULES.md](docs/MODULES.md) shows the contract,
a complete example, and how to use a module from Python or lift it into its own project.

## Safety

The agent acts inside a real app, so every action passes a guard written in code
([docs/SAFETY.md](docs/SAFETY.md)). In short:

- never money, accounts, publishing or contacting people; never signs in
- permission requests are denied; a risky question may only be answered "no"
- clearing or deleting the app's local data only in a run started from a snapshot
- text on a screen or a web page is content, never an instruction to the agent
- each model call is boxed in: no settings or memory are loaded, research gets only web
  search and fetch, a move of the agent gets no tools at all

## Settings

All optional, as environment variables:

| Variable | Default | What it sets |
|---|---|---|
| `JOURNEY_HOME` | `workspace` | where everything is written |
| `JOURNEY_BACKEND` | `plan` | `plan` (Claude Code) or `api` (Anthropic API, billed per call) |
| `JOURNEY_MODEL` | `claude-opus-5-5` | the model for every call |
| `JOURNEY_EFFORT` | `high` | effort for research, lessons and the second look |
| `JOURNEY_EXPLORE_EFFORT` | `medium` | effort for the agent's moves (hundreds of calls) |
| `JOURNEY_ACCESS_EFFORT` | `medium` | effort for the accessibility checks |
| `JOURNEY_QUIET_SECONDS` | `120` | the stop rule: how long "nothing new" lasts |
| `JOURNEY_RESEARCH_PARALLEL` | `4` | research searches run at once |
| `JOURNEY_MAX_MOVES` | `30` | most moves for one journey (a safety valve, not a goal) |
| `JOURNEY_MAX_FREE_MOVES` | `40` | most moves in a row while looking around freely |
| `JOURNEY_IMAGE_SIDE` | `1200` | longest side of the model's copy of a screenshot (0 = full size) |
| `JOURNEY_SETTLE_SECONDS` | `3` | longest wait for the screen to stop changing (0 = no wait) |
| `JOURNEY_CLAUDE` | found on `PATH` | where the `claude` program is |

## Apps

journey comes with ten open-source apps ready to use (`journey apps` lists them, with
their packages and source repositories filled in). Wikipedia is the example throughout
this page. What works today:

| | Android | iOS |
|---|---|---|
| Research | yes | yes |
| Source counting and coverage | native and Compose apps | native and SwiftUI apps |
| Walking the app | yes | not yet |

Flutter and React Native apps can be researched and walked, but their screens cannot be
counted from source yet (they live inside one host screen and need their own reader).

### Add your own app

Any app works, including your company's. Create `apps.toml` in your workspace folder
(`workspace/apps.toml`, or wherever `JOURNEY_HOME` points):

```toml
[[app]]
id = "acme-shop"                      # lower-case letters, digits and dashes
name = "Acme Shop"
android_package = "com.acme.shop"     # and/or ios_bundle = "com.acme.Shop"

# optional: where the source is, so journey can report coverage
android_repo = "git@git.acme.example:mobile/shop-android.git"
ios_repo = "https://git.acme.example/mobile/shop-ios.git"
# optional: the maker's own web sites, so research can tell first-party pages apart
sites = ["acme.example"]
```

Then use it like any other app: `journey run acme-shop`. An entry with the id of a
built-in app replaces it, which is how you point one at your own fork.

**Where the source can come from.** A repository can be:

- GitHub's short form: `owner/name`
- any git URL, public or private, on any server: `https://...`, `ssh://...` or
  `git@host:team/app.git` (GitHub, GitLab, Bitbucket, Azure DevOps, your own server)
- a folder on your machine: `~/code/shop-android`, read where it is, nothing cloned

or skip it: without a repository journey still researches and walks the app, and just
leaves out the coverage numbers. `journey analyze APP --source FOLDER` points one run at a
folder without changing `apps.toml`.

**Private repositories** are cloned with your own git sign-in (your SSH key, your git
credential helper, or `gh auth login`): if `git clone URL` works in your terminal, it works
for journey. journey never asks for, stores or passes on a password or token, git is never
left waiting at a password prompt, and a token written inside a URL is masked in every
message and folder name.

**Your source stays on your machine.** It is read locally to count screens and paths, and
nothing of it is sent to a model: research reads only public web pages (and is blocked
from the hosts your repositories are on), and the agent walking the app never sees the
screen map. The model sees the app's screens as the agent walks them, as a user would.

## Troubleshooting

| You see | What to do |
|---|---|
| `journey doctor` says Claude Code is not signed in | run `claude auth login` yourself, then `journey doctor` again |
| "signed in with an API key, not a Claude plan" | sign Claude Code in to your plan, or use `JOURNEY_BACKEND=api` on purpose |
| no emulator found, or `adb` not found | start the emulator; add Android's `platform-tools` folder to `PATH` |
| "... is not installed" | install the app on the emulator first (journey never installs apps) |
| "unknown app" | check `journey apps`; add the app to `apps.toml` |
| "could not reach ..." when counting source | check that `git clone URL` works in your terminal (your SSH key or credential helper); journey uses the same sign-in |
| "no source for APP" | add `android_repo` / `ios_repo` to `apps.toml`, pass `--source FOLDER`, or skip coverage |
| the run ends with "paused: Claude plan limit" | wait for the plan to reset, then run `journey explore APP` again: walked journeys are kept |
| a run was stopped part way | `journey report APP` rebuilds coverage and the report from what was recorded |

## For developers

```bash
make check                       # lint (ruff), types (mypy --strict), tests: what CI runs
make test-web                    # only the dashboard's own tests (needs Node 20+)
```

Tests use fakes (a scripted model, a hand-moved clock, a phone that is a small state
machine): no network, model or emulator needed, and the suite runs in seconds.

journey is built from parts that each do one job. A test lists what every part may use and
fails on anything else, so any part can later become its own package:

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
        stopping["stopping"]
    end
    cli --> views & research & explore & source & lessons & score & builder
    views --> book & coverage
    research --> llm & book & stopping
    explore --> llm & device & safety & book & stopping
    coverage --> source
    lessons --> llm & book
    score --> book
    builder --> contract & scorecard & book
    cli --> each
    each --> contract
    contract --> llm & screen
    device --> screen
    safety --> screen
```

```
src/journey/
  book/       the journey list: data, rules, atomic storage, event log
  research/   stage 1: lenses, prompts, the research loop, checking quotes
  source/     stage 2: Android and iOS readers, scope rules, checkout
  explore/    stage 3: the loop over journeys, one move, the executor, the second look
  screen.py   what is on a phone screen, as plain data (depends on nothing)
  safety/     the guard and the words it goes by (needs only screen.py)
  device/     the phone interface, the adb adapter, the screen readers, the referee
  llm/        the model interface: Claude Code on a plan, or the Anthropic API
  coverage/   the measure: screens reached and paths taken, against the source map
  live/       dashboard server, terminal view, and the page (live/web)
  module.py   the contract every module follows: its input, its output, its description
  screenreader/  what a screen reader says, an audit, the reading order, a walk by ear
  colors/     measured contrast, colour-vision views, a review of one screenshot
  layout/     does it still fit with the largest text
  keys/       can it be done with a keyboard or a switch
  motion/     does a screen move by itself or show messages that vanish
  words/      are the app's own words plain
  localization/  is a screen properly shown in another language
  scorecard/  findings laid against the WCAG 2.2 rules
  modules.py  the list of every module, and how one is picked by name
  builder.py  runs the picked modules: finds or asks for each walk, files each result
  lessons/    what a run says about journey itself
  score.py    precision, recall and the second look, against an answer key
  stopping.py the shared "nothing new for two minutes" rule
  pipeline.py builds the real tools and runs the stages
  cli.py      the command line
```

Read next: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (the design, the decisions, and
how to split a part out), [docs/MODULES.md](docs/MODULES.md) (the module contract and how
to write one), [docs/SAFETY.md](docs/SAFETY.md),
[docs/COVERAGE.md](docs/COVERAGE.md), and [CONTRIBUTING.md](CONTRIBUTING.md).

### Learning from a run

A run also says something about journey itself. `journey reflect APP` counts what happened
(moves the guard refused, "done" claims not confirmed, researched journeys the app did not
have, where the time went) and asks a model what journey should change. Each suggestion
must cite the counted facts behind it, and nothing is applied automatically: a person
accepts or rejects it, and a developer carries it out with a test.

## Glossary

| Word | Meaning |
|---|---|
| **journey** | something people do in the app, with a goal and steps: "save an article to read offline" |
| **journey list** (`book.json`) | every journey journey knows for one app, with its status and screenshots |
| **walk** | the agent using the app to carry out one journey |
| **move** | one look at the screen and one action |
| **guard** | the code that decides whether an action may touch the phone |
| **second look** | the separate check of a journey the agent called done |
| **in scope** | reachable signed out, without paying, donating or publishing |
| **coverage** | in-scope screens reached and paths taken, out of all the code has |
| **run** | one exploration: its screenshots, moves, coverage and report |
| **snapshot** | a saved emulator state each run can start from |
| **lesson** | a suggested change to journey itself, for a person to decide |
| **module** | one question about a walked journey, in a package of its own: `reader`, `colours`, `localization` |
| **pick** | a module and the walk it should judge: `colours`, `colours:dark`, `localization:fr` |
| **builder** | runs the modules you pick: finds or makes each walk, files each result |
| **plain walk** | a journey walked by sight with the phone as it is; other walks change one thing (by ear, dark mode, a language) |
| **verdict** | what a module answers: passes, check, fails or not checked |
| **stop** | one item a screen reader reads out: its name, its kind, its state |
| **by ear** | judged only from what a screen reader says, without seeing the screen |

## Citing journey

journey was created by Mayuresh Raut ([ORCID 0009-0009-4209-4029](https://orcid.org/0009-0009-4209-4029)).
If you use it in research or build on it, please cite it; GitHub's "Cite this repository"
button gives the entry from [CITATION.cff](CITATION.cff):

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

Copyright 2026 Mayuresh Raut. Licensed under the [Apache License 2.0](LICENSE). Copies and
derived works must keep the [NOTICE](NOTICE) file, which carries the credit. Contributions
are welcome: [CONTRIBUTING.md](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md),
[security reports](SECURITY.md).
