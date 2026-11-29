# Modules

A **module** is one question about a walked journey. Each module lives in a package of its
own, knows no other module, and follows one small contract: it is handed a journey as it
was walked (or one screenshot) and gives back a verdict, a summary and findings. So you can
run one, several or all of them, and adding a module changes nothing else.

| Pick it as | What it finds out | Who it is for | The walk it judges |
|---|---|---|---|
| `reader` (default) | **Screen reader, replayed.** Code builds what a screen reader says on each screen. At each step the model hears only that and picks; code compares its pick with the control the walk used. Also flags unnamed controls, vague names, small targets and a reading order that jumps | blind people | light |
| `by-ear` (opt-in) | **Walked by ear.** The agent walks the journey again with no picture at all, only what a screen reader says, finding its own way. Every move is decided by the model, so it costs a full walk; it runs only when you name it | blind people | its own: `by-ear` |
| `keys` (default) | **Keyboard and switch.** Can each control a step used take focus? Flags long presses and sideways swipes with no other way. Code only | people who cannot use touch | light |
| `colours` (default) | **Colour and contrast.** Code measures the contrast of each text, each icon and each text field's edge from the pixels, and renders the screen for red-weak, green-weak, blue-weak and no-colour vision; the model reports what stops working | colour-blind and low-vision people | light; also `colours:dark` |
| `layout` | **Largest text.** With text at 200%: is anything cut off, clipped, overlapping or out of reach? | low-vision people | `large-text` |
| `motion` | **Motion and time.** Each new screen is watched without touching it: content that keeps moving with no pause, messages that vanish. Code only | slow readers, magnifier and screen-reader users | its own: `motion` |
| `words` (default) | **Plain words.** The model judges only the app's own words for jargon, unclear buttons and errors | people with cognitive disabilities, second-language readers | light |
| `localization:CODE` (opt-in) | **Localization.** With the app set to another language (`localization:fr`, `localization:ar`): is everything translated, does it fit, are dates and numbers right, is the screen mirrored for right-to-left languages? Code finds placeholders shown raw and texts that did not change | people who use the app in another language | `language=CODE` |

`journey modules` prints this list from the code, so it is always current.

Two things worth knowing before reading a result:

- **Touch targets** come in two sizes. Smaller than 24 dp breaks a WCAG rule and is a
  finding; between 24 and 44 dp is only a hint, a place to look.
- **`colours` measures pictures with Pillow** (`pip install "mobile-journeys[fast]"`).
  Without it the module says "not checked" and tells you why; it never guesses.

- **Default** modules judge the light walk, so they need no walk of their own. They run
  when you name nothing. The screen-reader check among them is the replayed one.
- `all` adds the modules that need their own walk (`colours:dark`, `layout`, `motion`).
- **Opt-in** modules (`by-ear`, `localization:CODE`) run only when you name them.

## The walks

A module judges a journey as it was walked, and there is more than one way to walk it:

| Walk | What it is |
|---|---|
| `light` | The ordinary walk, with the phone and the app in light mode. Every other walk follows the route it found |
| `dark` | The same route with the phone and the app in dark mode |
| `large-text` | The same route with the phone's text at its largest (200%) |
| `motion` | The same route; each new screen is first watched for a few seconds without a touch, to see what moves or vanishes by itself |
| `by-ear` | Walked with no picture: the agent gets only what a screen reader says and finds its own way |
| `language=CODE` | The same route with the app set to another language |

`journey modules` prints this list too, and the dashboard says what a walk is wherever it
names one.

**Every walk names its theme.** The phone is set to light mode (dark for the dark walk)
for the length of the walk and put back afterwards. Some apps keep a theme of their own
and ignore the phone. So code measures from the screenshots whether the app is light or
dark: at the start, and then from the last screens of each journey as it is walked (some
apps open on a screen that is dark in every theme, so the start screen alone is only a
first hint). When the app shows the wrong theme, the agent first switches the app's own
theme, as a step that is in no journey's screenshots. A journey that changes the theme
therefore does not leave it changed for the journeys after it. If the app cannot be
switched, the walk still happens, records the theme it was really in, and `colours` says
"not checked" for it instead of passing dark screens off as light ones.

## The builder: run what you pick

```bash
journey build wikipedia                                    # the default modules, every completed journey
journey build wikipedia --with reader,keys,words           # just these three
journey build wikipedia --with colours,colours:dark        # the same module on two walks
journey build wikipedia --with localization:fr --journey ID   # one module, one journey
journey build wikipedia --with all                         # the default ones and those with their own walk
journey build wikipedia --with by-ear --journey ID         # opt-in: the agent finds its way by ear
journey build wikipedia --with research,source,walk,reader # the three stages first, then a module

journey scorecard wikipedia                                # the WCAG 2.2 table; --save card.md, --json
```

What the builder does, in order:

1. **Works out the walks.** Modules judge what a walk saved. Most judge the *light* walk
   (by sight, phone and app in light mode). Some need a walk of their own: by ear, with
   the largest text, in dark mode, in another language.
2. **Reuses or makes each walk.** A walk saves every screenshot, every screen's elements
   and the control each step used, so one walk can be judged again and again with no phone.
   A walk that is missing is made on the emulator first, from the snapshot that is set;
   `--rewalk` makes them again; `--no-walk` never touches the phone (modules whose walk
   is missing say "not checked").
3. **Replays instead of deciding again.** A walk in dark mode, with the largest text or
   in another language follows the moves the light walk already made: the same control
   on the same kind of screen, found without its words. The model is asked only where
   the app no longer matches. Every replayed move still passes the guard, and the walk
   still gets its second look. So such a walk costs one model call for a journey, not
   one for every move. (The walk by ear is never replayed: finding the way is its point.)
4. **Runs only the picked modules** and files each result under the pick's name. Running a
   module again replaces that one result and keeps the rest.

```mermaid
flowchart LR
    pick["you pick<br/>reader, colours:dark,<br/>localization:fr"] --> builder
    subgraph builder["builder"]
        walks["which walks?<br/>light · dark · language=fr"] --> saved{"saved?"}
        saved -- no --> phone["walk it on the emulator<br/>from the snapshot, following<br/>the light walk's moves"]
        saved -- yes --> material["one journey as walked:<br/>screens, pictures, steps"]
        phone --> material
    end
    material --> m1["reader"] & m2["colours"] & m3["localization"]
    m1 & m2 & m3 --> result["a verdict, a summary, findings"]
    result --> file["results.json · dashboard · scorecard"]
```

Walks made for modules run on a scratch copy of the journey list under `walks/<walk>/`, so
your real list, its statuses and its runs are never touched. Phone settings (text size,
dark mode, the app's language) are set for the walk and always put back.

## One module, one screenshot

```mermaid
sequenceDiagram
    participant Y as You
    participant M as A module
    participant C as Model
    Y->>M: one screenshot (and the screen's elements, if you have them)
    M->>M: code measures what it can
    opt the module uses a model
        M->>C: the picture, and what code found
        C-->>M: what it sees, and how serious it is
    end
    M-->>Y: a verdict, a summary, findings
```

Every module that can judge a single screen also works with no app, no walk and no phone:

```bash
journey use colours --png shot.png                                # contrast and colour vision
journey use reader --png shot.png --tree shot.json --want "my open tabs"
journey use localization --png shot.png --language fr
journey use keys --png shot.png --tree shot.json --json           # code only, no model
```

`--tree` is the screen's elements as a walk saves them (`shots/0001.json`). Modules that
read text or focus need it; modules that look at pixels do not.

## On the dashboard

![The pick-modules page: every module with a tick box, the command it writes, and each journey against what was run](images/modules-page.png)

Open a journey, then "Full details". Its page gives the short answer first: every module's
verdict in one row, then one sentence per module. The findings are one click away, counted
by kind in the line that opens them.

The "modules" link opens the page above: the modules in three short groups, by what
running them takes. Tick the ones you want and the page writes the `journey build` command
for you to copy. The dashboard is read-only: it shows results and writes commands; it
never starts a run.

## How a verdict is reached

Every module answers **passes**, **check**, **fails** or **not checked**, and every finding
is **blocks**, **serious**, **minor** or a **hint** (a place to look that counts for
nothing). The same rule as everywhere in journey: **code measures and compares, the model
perceives.** The model picks an item by ear, or reports what it sees in a picture and how
serious it is. Code does the rest: it compares the pick with what the walk did, measures
the contrast, and sets the verdict. A walk that was stopped, ran out of moves or never
started is "not checked", never a failure: it says nothing about the app. That holds for
every walk, the light one too, and for a walk under a setting that stopped where the
light walk had not got through either.

The accessibility modules name the WCAG 2.2 rules their findings bear on, and the
scorecard lays every finding against those rules: fails, no problem found, or not checked.

Modules use the same model as the rest (Claude Opus 5.5) at medium effort
(`JOURNEY_ACCESS_EFFORT`). On Wikipedia a step by ear cost about $0.01 and a screen's
colour or large-text review about $0.04. A replayed walk of one journey takes about a
minute and one model call (the second look); a walk the model decides move by move (the
light walk, the walk by ear) takes one to two minutes and a call for every move.

What this is not: a replacement for testing with people who use these tools every day, or
a statement that an app conforms to WCAG. A machine can show that a rule is broken; it
cannot show that a rule is met. The scorecard says "no problem found", never "passes".

## Write your own module

A module is one file that exposes a `Module`: its name, the walk it judges, and a function
from a walked journey to a result. [Writing a module](WRITING_A_MODULE.md) shows the contract,
a complete example, and how to use a module from Python or lift it into its own project.
