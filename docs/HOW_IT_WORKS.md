# How it works

What journey does with an app, step by step, and what it checks of its own results. For how
the code is put together, see [ARCHITECTURE.md](ARCHITECTURE.md).

- [The three stages](#the-three-stages)
- [One move of the agent](#one-move-of-the-agent)
- [How a journey ends](#how-a-journey-ends)
- [What journey checks of itself](#what-journey-checks-of-itself)
- [Learning from a run](#learning-from-a-run)

## The three stages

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
   list of journeys, each with a goal, where it likely starts, its steps, the
   *conditions* it depends on when a source names them (a region, a kind of account, a
   feature flag, hardware, a paid tier, a platform), and the web pages that back it. The
   maker's own pages (store notes, help, FAQ) come first; never its code or strings.
2. **Source** counts the app's screens and the paths between them in its source code
   (Android and iOS). This is a measuring stick only: the agent never sees it.
3. **Explore** has an AI agent use the app on an Android emulator the way a person would
   (Android only: an iOS app is counted from source, never walked). It walks
   every journey, saves a screenshot of every screen on the way, and keeps the list true to
   the app: it adds journeys it finds, corrects ones that differ, and removes ones the app
   does not offer. What the app showed outranks what a web page said. Names from research
   are hints, matched by meaning. A journey whose condition this setup does not meet
   stops early as "not available in this setup", which is not the same as "not in the
   app". Every journey starts afresh: a journey that switches the app's language,
   region, theme or sort order does not leave it switched for the next one. The emulator
   snapshot is loaded once a walk; between journeys the app's data is cleared and the
   permissions it had granted again (or, with `--reset snapshot`, the snapshot is loaded
   again). After a clear the app shows its first-launch screens: the agent gets past them
   once, signed out, and later journeys follow those moves as a recipe (a dialog that
   shows only sometimes is an optional step of it). What they set (a region) comes back;
   other settings the snapshot had do not. The run records how and how often (`restores`
   in `run.json`). Code then compares the app's first screen with the one the walk
   began on: where it is clearly different (a full map now empty, another screen), the
   agent gets a few moves to bring it back, also kept as a recipe; where it cannot, the
   run names the journeys that started that way (`start_state`). A journey that needs
   something there first (a starred item) makes it true first, or stops as
   `precondition`.

Both research and exploration stop by the same rule: **nothing new for two minutes.** For
research, new means a new journey. For exploration it also means a kind of screen not
seen before, so the agent keeps going while it still reaches new parts of the app.

## One move of the agent

Every action passes a **guard** written in code before it can touch the phone, and every
"done" gets a **second look** from a separate check that sees the screenshots and the
names the agent gave the screens, not the agent's reasoning.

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
        X->>V: check the last screenshots, while the screen is still there
        V-->>X: confirmed; or not shown, and why: 3 more moves to show it, then one more look
    end
```

What a finished walk looks like on a journey's own page, with what each module found
below it:

![A journey's page: the walk with its screenshot strip, the expected steps and sources, then each module's verdict and findings](images/journey-page.png)

## How a journey ends

```mermaid
stateDiagram-v2
    direction LR
    [*] --> to_walk: research or the agent adds it
    to_walk --> walking: the agent starts
    walking --> completed: done, and the second look agrees
    walking --> said_done_not_confirmed: done, but even after 3 more moves the screenshots do not show it
    walking --> stopped_at_a_safety_limit: the next step would pay, sign in or publish, or a condition is not met here
    walking --> not_in_the_app: the app does not offer it
    walking --> not_finished: out of moves, stuck, an app error, a condition not met...
    to_walk --> needs_sign_in: needs an account (left out of scope)
    to_walk --> removed: the agent learns it is not real
```

In words: a journey is added by research or by the agent, then walked. A walk ends as
**completed** (done, and the second look agrees), **said done, not confirmed** (even after
3 more moves the screenshots do not show it), **stopped at a safety limit** (the next step
would pay, sign in or publish, or a condition is not met here), **not in the app**, or
**not finished** (out of moves, stuck, an app error). Before any walk, a journey can be
moved out of scope as **needs sign-in**, or **removed** when the agent learns it is not real.

## What journey checks of itself

Three checks are built in, and you can add a fourth. Each is narrower than its name:

- **Sources are checked.** Every researched journey cites pages with the exact words that
  support it, and code opens each page and looks for those words. While research runs,
  a quote that is not on its page is shown back to the model once, with the page's own
  text nearest to it, to copy the right words or drop the citation; code checks the new
  words again. A quote counts as found only when it is three words or more, matches whole
  words, and is in the text a reader sees (not in a comment, a script, a template or an
  element the page itself hides). Found means the words are on the page, not that the page
  is right. Few quotes pass: on Wikipedia, 14 of 137 cited quotes were found on their page,
  and most researched journeys had no quote found at all. `journey lessons` says how many
  were not. A page can also be written to steer the model that reads it, so one research
  reply takes at most two journeys off the list (removed, or moved out of scope as needing
  an account); the rest stay. The ids a reply says it "also found" are taken at its word
  and are not checked, so the "found N of about M" estimate trusts the model there.
- **"Done" is checked.** A separate look at the last screenshots, without the agent's
  notes, decides whether the result is really shown. If not: "said done, not confirmed".
  It is the same model looking at the same screenshots, so it catches slips, not blind spots.
- **Completeness is estimated.** Every search that finds a journey is recorded, which gives
  "found N of about M journeys" rather than only "we stopped finding more". Once the list
  holds more journeys than the estimate, the estimate is plainly too low and is not shown.
- **Your answer key.** A person marks what is true:

```bash
journey score wikipedia --fill   # asks one question at a time: y, n, Enter to skip, q to stop
journey score wikipedia          # how many are real, and how often the second look agreed
```

`--fill` shows each journey's goal and how the walk ended (not what the second look said),
with the link to its page for the screenshots, and asks two things: is this something people
really do, and (for journeys called done) do the last screenshots show the result? At
the end it asks for real journeys that are not on the list at all. Every answer is saved
at once, so you can stop and go on later. The answers are yours: journey never fills one
in. (`--init` only writes `answer_key.json` for editing by hand.) Only what you decided
is counted; after a new run the new journeys are added and your answers are kept. A
"shown" answer counts only against the walk whose screenshots it was about.

Read the numbers for what they are: one person's check, made after seeing journey's list.
"Recall" counts as missed only the journeys that person typed in, so it is 100% unless
someone names one; it is not measured against an independent list of the app's journeys.

**Coverage** is measured by the phone, never by the model: which of the app's code screens
were really showing ([Coverage](COVERAGE.md)). Screens that need an account,
debug screens, and screens that only open after paying, donating or publishing are left
out of scope, each with a written reason.

## Learning from a run

A run also says something about journey itself. At the end of every walk (or with
`journey reflect APP`), journey counts what happened
(moves the guard refused, "done" claims not confirmed, researched journeys the app did not
have, where the time went) and asks a model what journey should change. Each suggestion
must cite the counted facts behind it, and nothing is applied automatically: a person
accepts or rejects it, and a developer carries it out with a test.

A lesson is about journey, not about the app that was tested, so it has to hold for any
app on Android or iOS. A suggestion that would only make journey better at one app (a rule
for one of its screens, a word only it uses) is left out, and `journey reflect` says which
ones it left out. Each lesson says why it applies beyond the app that showed it, and
`journey lessons` shows how widely it has been seen: "seen in 1 app only so far" until a
second app raises the same thing.
