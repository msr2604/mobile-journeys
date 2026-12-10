# Modules

A **module** is one question about a walked journey. Each module lives in a package of its
own, knows no other module, and follows one small contract: it is handed a journey as it
was walked (or one screenshot) and gives back a verdict, a summary and findings. So you can
run one, several or all of them, and adding a module changes nothing else.

| Pick it as | What it finds out | Who it is for | The walk it judges |
|---|---|---|---|
| `reader` (default) | **Screen reader, replayed.** Code builds what a screen reader says on each screen. At each step the model hears only that and picks; code compares its pick with the control the walk used. Also flags unnamed controls, vague names, small targets and a reading order that jumps. Web content inside the app is not judged, and the result says so | blind people | light |
| `by-ear` (opt-in) | **Walked by ear.** The agent walks the journey again with no picture at all, only what a screen reader says, finding its own way. Every move is decided by the model, so it costs a full walk; it runs only when you name it | blind people | a walk of its own: `by-ear` |
| `keys` (default) | **Keyboard.** Does each control a step used say it can take focus? Flags a long press or a sideways swipe that only a finger can make (on a control that does not say it takes one). Code only: it presses no key, so focus order, visible focus and focus traps are not looked at, and on Flutter "can take focus" is about the screen reader's focus | people who cannot use a touch screen | light |
| `colours` (default) | **Colour and contrast.** Code measures the contrast of each text, each icon and each text field's edge from the pixels, and renders the screen for red-weak, green-weak, blue-weak and no-colour vision; the model reports what stops working | people with low vision or who see colour differently | light; also `colours:dark` |
| `layout` | **Largest text.** With text at 200%: is anything cut off, clipped, overlapping or out of reach? | people with low vision | `large-text` |
| `motion` | **Motion and time.** Each new screen is watched without touching it: content that keeps moving with no pause, messages that vanish. Code only | people who read slowly, use a magnifier or are distracted by movement | `motion` |
| `words` (default) | **Plain words.** The model judges only the app's own words, as the screen shows them, for jargon, unclear buttons and errors. Only an unclear error about what was typed or chosen counts against a rule (3.3.3) | people with cognitive or learning disabilities, and second-language readers | light |
| `localization:CODE` (opt-in) | **Localization.** With the app set to another language (`localization:fr`, `localization:ar`): is everything translated, does it fit, are dates and numbers right, is the screen mirrored for right-to-left languages? Code finds placeholders shown raw and texts that did not change | people who use the app in another language | `language=CODE` |

`journey modules` prints this list from the code, so it is always current.

Two things worth knowing before reading a result:

- **Touch targets** come in two sizes. Smaller than 24 dp breaks a WCAG rule and is a
  finding; between 24 and 44 dp is only a hint, a place to look. A link inside a
  sentence, a row cut off by the edge of its list and a map's pins are not held to it.
- **`colours` measures pictures with Pillow** (`pip install "mobile-journeys[fast]"`).
  Without it the module says "not checked" and tells you why; it never guesses.

- **Default** modules judge the light walk, so they need no walk of their own. They run
  when you name nothing. The screen-reader check among them is the replayed one.
- `all` adds the modules that judge another way of seeing each screen (`colours:dark`,
  `layout`, `motion`). One second pass keeps all of those, so none needs a walk of its own.
- **Opt-in** modules (`by-ear`, `localization:CODE`) run only when you name them.

## One walk, then one second pass

**The walk.** The agent goes through each journey by sight, with the phone and the app in
light mode. Nothing else happens during it, so nothing can disturb it.

**The second pass.** When a module needs the same screens another way, the saved route is
followed once more, and each new screen on it is also kept:

| Kept as | What it is |
|---|---|
| `dark` | the same screen in dark mode |
| `large-text` | the same screen with the phone's text at its largest (200%) |
| `language=CODE` | the same screen with the app set to another language |
| `motion` | what moved or vanished while the screen was watched for a few seconds, untouched |

For each of the first three the phone is switched for a moment, the picture and the
screen's elements are saved, and the phone is put back. **Nothing is pressed while the
phone is switched.** So no journey is ever walked in dark mode or in French. One second
pass serves every module that asked: there is never a dark walk, then a large-text walk,
then a French walk.

The second pass follows the walk's saved moves and asks the model only where the app no
longer matches. A screen is kept once per frame: an article is one screen however far it
has scrolled.

The one exception is `by-ear`: there the agent has no picture and finds its own way,
which is the point of it, so it is a walk of its own.

`journey modules` prints this list, and the dashboard says what each one is wherever it
names it.

**What switching can cost.** An app draws its screen again when a setting changes, and a
few screens do not come back: an open menu or a drawer closes. Each picture says whether
it shows the same screen as before; one that does not is kept for a person to look at and
never judged. When the screen is gone afterwards, the move that opened it is made once
more so the second pass goes on where it was, and that screen is left alone for the rest
of the pass. The run's record counts what was taken and lost (`captures` in `run.json`).
Because this happens in the second pass, it can cost a picture and never the walk.

**The theme.** The phone is set to light mode for the walk and put back afterwards. Some
apps keep a theme of their own and ignore the phone. So code measures from the screenshots
whether the app is light or dark: at the start, and then from the last screens of each
journey (some apps open on a screen that is dark in every theme, so the start screen alone
is only a first hint). When the app shows the wrong theme, the agent first switches the
app's own theme, in a step that is in no journey's screenshots. If the app cannot be
switched, the walk still happens, records the theme it was really in, and `colours` says
"not checked" for it instead of passing dark screens off as light ones.

## The builder: run what you pick

```bash
journey build wikipedia                                    # the default modules, every completed journey
journey build wikipedia --with reader,keys,words           # just these three
journey build wikipedia --with colours,colours:dark        # the same module on two walks
journey build wikipedia --with localization:fr --journey ID   # one module, one journey
journey build wikipedia --with all                         # the default ones, dark mode, largest text, motion
journey build wikipedia --with by-ear --journey ID         # opt-in: the agent finds its way by ear
journey build wikipedia --with research,source,walk,reader # the three stages first, then a module

journey scorecard wikipedia                                # the WCAG 2.2 table; --save card.md, --json
```

What the builder does, in order:

1. **Works out what it needs.** Modules judge what a walk saved: its screens in light
   mode, and for some modules the same screens in dark mode, with the largest text, in
   another language, or what moved on them.
2. **Reuses what is saved.** A walk saves every screenshot, every screen's elements and
   the control each step used, so it can be judged again and again with no phone.
3. **Walks what is missing.** No light walk yet: the agent walks the journeys. Other ways
   of seeing missing: one second pass along the saved route keeps all of them.
   `--rewalk` makes them again; `--no-walk` never touches the phone (modules whose
   material is missing say "not checked").

```mermaid
flowchart LR
    pick["you pick<br/>reader, colours:dark,<br/>localization:fr"] --> builder
    subgraph builder["builder"]
        walks["what is needed?<br/>light · dark · language=fr"] --> saved{"saved?"}
        saved -- no --> phone["on the emulator, from the snapshot:<br/>the walk, then one second pass<br/>keeping each screen every way needed"]
        saved -- yes --> material["one journey as walked:<br/>screens, pictures, steps"]
        phone --> material
    end
    material --> m1["reader"] & m2["colours"] & m3["localization"]
    m1 & m2 & m3 --> result["a verdict, a summary, findings"]
    result --> file["results.json · dashboard · scorecard"]
```

**Which walk a result was judged on.** Each result in `results.json` names its walk (`walk`)
and the run it came from (`run`, a UTC timestamp). The journey page says it in words: "Judged
on the second pass of Nov 29, 10:26 AM". A result is **out of date** when that walk is older
than the journey's light walk (the route every other way of seeing is compared with), or
when a newer walk of its own kind is now saved. Nothing is wrong with the file then, but the
result no longer describes the journey as last walked: the journey page and Issues say "out of
date: build again", and `journey build` and `journey scorecard` end with a one-line warning
that names the modules to build again ("3 results were judged on an older walk: run
`journey build wikipedia --with colours:dark,layout,motion` again"). This is worked out
each time the file is read, never saved into it.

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

![The pick-modules page: every module with a tick box, in three groups by what running it takes (judged from the walk you have, needs a second pass on the emulator, only when you ask), and the command the page writes](images/modules-page.png)

Open a journey, then "Full details". Its page gives the short answer first: every module's
verdict in one row, then one sentence per module. The findings are one click away, counted
by kind in the line that opens them.

The "modules" link opens the page above: the modules in three short groups, by what
running them takes. Tick the ones you want and the page writes the `journey build` command
for you to copy. The dashboard is read-only: it shows results and writes commands; it
never starts a run.

## How a verdict is reached

Every module answers **no problem found**, **check**, **fails** or **not checked**, and
every finding is **blocks**, **serious**, **minor** or a **hint** (a place to look that
counts for nothing). The same rule as everywhere in journey: **code measures and compares, the model
perceives.** The model picks an item by ear, or reports what it sees in a picture and how
serious it is. Code does the rest: it compares the pick with what the walk did, measures
the contrast, and sets the verdict. A walk that was stopped, ran out of moves or never
started is "not checked", never a failure: it says nothing about the app. That holds for
every walk, the light one too, and for a walk by ear that stopped where the light walk
had not got through either. A walk by ear that found no way on where the light walk got
through is only something to look at: a model that could not finish with no picture does
not show that a person could not. Pictures kept along the light route (dark mode, the largest
text, another language) are not walks: where the pass that took them ended says nothing
about the setting, and a way of seeing with no picture is "not checked".

The accessibility modules name the WCAG 2.2 rules their findings bear on, and the
scorecard lays every finding against those rules: **fails** (a serious or blocking
finding), **to look at** (only minor ones: something a person should judge, which does
not by itself show the rule is broken), **no problem found**, or **not checked**.
A rule reads "no problem found" only when a module that covers it judged every completed
journey of the list. A module that judged some of them leaves the rule "not checked",
and the row says how far it got ("motion: 41 of 42 journeys"). A finding is counted once,
however many screens or journeys show it; the row says in how many journeys it turned up.

Modules use the same model as the rest (`JOURNEY_MODEL`) at medium effort
(`JOURNEY_ACCESS_EFFORT`). What it costs depends on the app and on the model's prices,
so take these as one measurement and not a promise: on Wikipedia for Android, with
Claude Opus 5.5 in November 2026, a step by ear cost about $0.01 and a screen's colour or
large-text review about $0.04. A light walk of one six-move journey took about two
minutes and $0.45 (a model call for every move). The second pass along the same journey,
keeping dark mode, the largest text, French and motion, took about three minutes and
$0.21: five of its moves were replayed, and the model made six (confirming the app is
ready, where a picture had closed a panel, and judging the end). A whole walk adds up: the
walk of all 64 Wikipedia journeys took 3 h 03 min and $53.60, for the walk alone (research
and the modules come on top). Every run's own cost is on
the dashboard.

What the screen reader says is simulated in code, from the screen's tree, not heard from a
real one. Measured against TalkBack on 20 native Wikipedia screens (the ones it was adjusted
on) it makes 249 of TalkBack's 250 stops, in the same order, and no stop TalkBack does not
make. That shows it still matches those screens, not how it does on an app it has not
seen. It says
nothing of Flutter screens, screens drawn mostly by Compose, or web content; it does not
read web content (so nothing inside a web page is judged), headings or the hints TalkBack
adds
([how close it is](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/screenreader/README.md#how-close-it-is-to-talkback)).

What this is not: a replacement for testing with people who use these tools every day, or
a statement that an app conforms to WCAG. A machine can show that a rule is broken; it
cannot show that a rule is met. Modules and the scorecard say "no problem found", never "passes".

## Write your own module

A module is one file that exposes a `Module`: its name, the walk it judges, and a function
from a walked journey to a result. [Writing a module](WRITING_A_MODULE.md) shows the contract,
a complete example, and how to use a module from Python or lift it into its own project.
