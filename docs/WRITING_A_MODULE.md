# Writing a module

A module is one capability: "does what a screen reader says lead through this journey", "does this screen
work in dark mode", "is it translated". The modules live in
[mobile-a11y-lens](https://github.com/msr2604/mobile-a11y-lens); a new one is written there.
This page is for someone who wants to use a module from code, write a new one, or lift one
into a project of its own.

- [The contract](#the-contract)
- [What a module is given](#what-a-module-is-given)
- [What a module gives back](#what-a-module-gives-back)
- [Walks](#walks)
- [Write a module](#write-a-module)
- [Use a module from Python](#use-a-module-from-python)
- [Lift a module into its own project](#lift-a-module-into-its-own-project)

## The contract

Everything is in one file, [`a11y_lens/module.py`](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/module.py). A module
is described by a `Module`:

```python
Module(
    key="colours",                 # how it is picked
    label="Colour and contrast",   # for people
    about="...",                   # one line: what it finds out
    who="...",                     # who it helps
    judge=...,                     # (Tools, Walked) -> Result: a walked journey
    judge_shot=...,                # (Tools, Shot)   -> Result: one screenshot
    walk="light",                  # the walk it judges by default
    walks=("light", "dark"),       # the walks it can judge: colours:dark
    reference=False,               # also wants the light walk of the same journey
    uses_model=True,               # judging calls a model
    opt_in=False,                  # True: runs only when named, never by default or in "all"
    view=None, probe=None,         # a way of perceiving, or of watching (see Walks)
    rules={"contrast": ("1.4.3",)},  # WCAG 2.2 rules each kind of finding bears on
    version="colours-3",           # bump it whenever how it judges changes
)
```

A module must give `judge`, `judge_shot`, or both. Nothing else is required.

`journey build` keeps a result that is still current instead of judging it again: same
walk run, same light walk to compare with, same `version`. So a change to how a module
judges (its prompt, its rules, its code) must bump `version`, or saved results stay as
the old version made them. A module with a prompt uses the prompt's `VERSION`.

Three rules keep modules independent, and tests hold them
(`tests/test_architecture.py`):

1. A module imports only `a11y_lens.module`, `journey_core.screen` and, if it uses a model,
   `journey_core.llm`. Never another module, the phone, the journey list or the explorer.
2. The builder and the dashboard import no module. They are handed picks and results.
3. Only `a11y_lens/modules.py` knows every module: it is the list.

## What a module is given

**A walked journey** (`Walked`): what one walk of one journey saved.

| Field | What it is |
|---|---|
| `id`, `name`, `goal`, `done_when` | the journey |
| `steps` | one `Step` per move, in order |
| `ended` | how the walk ended: `completed`, `unverified`, `blocked`, `partial`, `not_found` |
| `outcome`, `stopped_by` | how it ended, in words; what stopped it (`guard`, `interrupted`, `out_of_moves`...) |
| `walk` | the walk this is from: `light`, `dark`, `language=fr` |
| `theme`, `theme_seen`, `wrong_theme` | the theme the walk was made for; the theme the app really showed, measured from its screens; and that theme when it is the wrong one (an app that kept its own). A module whose answer depends on the theme checks `wrong_theme` |
| `options` | what the walk's name says: `{"language": "fr"}` |
| `reference` | the light walk of the same journey, when the module asked for it |
| `finished` | the walk got to an end that says something about the app |

**A step** (`Step`): one move.

| Field | What it is |
|---|---|
| `name` | what this screen is |
| `screen` | its elements (`Observation`), as a screen reader gets them; `None` if not saved |
| `picture` | a function that reads its screenshot (PNG bytes); `None` if there is none |
| `kind`, `target`, `action` | what was done (`tap`, `type`, `scroll`...), on which element, in words |
| `text`, `submit`, `direction` | what was typed, whether Enter followed, which way a scroll went |
| `done` | the move reached the phone |
| `replayed` | the move followed the light walk's recipe instead of being decided by the model |
| `probed` | what the walk's probes found on this kind of screen |
| `missing` | the control this move used, by name, when this way of seeing its screen no longer shows it (found by its id, never by its words) |

**One screenshot** (`Shot`): `png`, optionally `screen` (its elements), a `name`, and
`options` (`{"language": "fr"}`, `{"want": "my open tabs"}`).

**Tools** (`Tools`): `tools.model()` is the model (it raises if none was given),
`tools.memo` is a scratch dict kept for one command, so a kind of screen judged for one
journey is not paid for again for the next, and `tools.platform` is the profile of the
platform the screens are from (`journey_core.platform`: its names for ids, dialogs and kinds
of control, its touch target). A module that needs one platform's names asks it there
and never writes them out itself.

Helpers in the same file: `screens(walked)` gives each kind of screen once;
`unfinished(walked)` answers "not checked" for a walk that never got to an end;
`stuck(walked, kind)` is the finding for a walk a setting blocked; `cut_short(walked)`
says in the summary that later screens were not seen; `verdict_of(findings)` adds
findings up to a verdict.

## What a module gives back

A `Result`:

```python
Result(verdict, summary, findings=(), facts={}, cost_usd=0.0)
Finding(kind, severity, where, detail)
```

- `verdict`: `no problem found`, `check`, `fails` or `not checked`.
- `summary`: one or two sentences a person can act on.
- `findings`: each with the module's own word for it (`kind`), how much it matters
  (`blocks`, `serious`, `minor`, or `hint`: a place to look that counts for nothing), where
  it is, and what is wrong in plain words.
- `facts`: numbers worth keeping (`{"screens": 7}`).
- `cost_usd`: what the model calls cost.

`not_checked("why")` is for when there was nothing to judge. A walk that was stopped by a
person, ran out of moves or never started is "not checked", never a failure.

The house rule: **code measures and compares; the model only perceives.** Let the model
report what it sees and how serious it is; set the verdict in code.

## Walks

How the builder turns picks into walks and results is in [Modules](MODULES.md) (for
users) and [Architecture](ARCHITECTURE.md) (for the code). What a module needs to know:

A module judges what a walk saved. What it judges is named by a string:

| Name | What the module is given |
|---|---|
| `light` | the journey as it was walked: by sight, with the phone and the app in light mode |
| `dark`, `large-text`, `language=CODE` | the same steps, each with its screen as it looked in dark mode, with the largest text, or in that language. A second pass along the saved route keeps these pictures; no journey is walked that way |
| `motion` (a module's `probe`) | the same steps, each with what the probe found while it watched the screen |
| `by-ear` (a module's `view`) | a walk of its own, made with the module's way of perceiving |

A module does not have to care how its `Walked` was made: a step of a `dark` walk has a
`screen` and a `picture` like any other. A screen that could not be kept another way (an
open menu that closed when the phone was switched) is a step with no `screen`.

Every walk starts from the emulator snapshot that is set, and is made in light mode. An
app with a theme setting of its own may still show its dark theme; code sees that from
the screenshots, and the agent switches the app's theme before a journey starts (not in
a walk by ear, where it cannot see the screen). `Walked.wrong_theme` says when that
failed.

A walk made again only to keep more of each screen follows the saved walk's moves where
the screens still match (`journey_walker/explore/replay.py`) and says so in `Step.replayed`.

Which modules run when nothing is named: those whose `walk` is `light` and that are not
`opt_in`. `all` adds every other way of seeing that a module which is not `opt_in` can
judge (`colours:dark`, `layout`, `motion`).

A module names its usual walk (`walk`) and every walk it can judge (`walks`). A name
ending in `=` takes a value from the pick: `walks=("language=",)` and the pick
`localization:fr` give the walk `language=fr` and `options == {"language": "fr"}`.

**Equipment.** A module whose `walk` is its own can hand the walk:

- `view`: how the agent perceives each screen. The screen-reader module's `ByEar` gives
  the agent only what a screen reader says and no picture.
- `probe`: a function `(look, observation) -> dict` run on each new kind of screen. It is
  handed a way to look and nothing else, so it cannot touch the phone. What it returns is
  saved and comes back in `Step.probed`.

The walk does not know what either is for.

A new phone setting (a new kind of walk) is added in `journey_walker/device/conditions.py` by what it
means, taught to each adapter (`journey_walker/device/android/settings.py`), and named in
`pipeline.SETTINGS`; a module then lists it in `walks`.

## Write a module

A complete module that flags screens with too many buttons:

```python
# src/a11y_lens/crowding/module.py
from a11y_lens.module import MINOR, Finding, Module, Result, Shot, Tools, Walked
from a11y_lens.module import not_checked, screens, verdict_of
from journey_core.screen import Observation

LIMIT = 12


def crowded(screen: Observation, where: str) -> list[Finding]:
    buttons = [e for e in screen.elements if e.clickable and e.area > 0]
    if len(buttons) <= LIMIT:
        return []
    return [Finding("crowded", MINOR, where, f"{len(buttons)} things to press on one screen")]


def judge(tools: Tools, walked: Walked) -> Result:
    findings = [f for _, step in screens(walked, pictures=False)
                if step.screen is not None for f in crowded(step.screen, step.name)]
    if not any(step.screen is not None for step in walked.steps):
        return not_checked("the walk did not save its screens: walk the journey again")
    return Result(verdict_of(findings), f"{len(findings)} crowded screens", tuple(findings))


def judge_shot(tools: Tools, shot: Shot) -> Result:
    if shot.screen is None:
        return not_checked("this needs the screen's elements (--tree)")
    findings = crowded(shot.screen, shot.name)
    return Result(verdict_of(findings), f"{len(findings)} crowded screens", tuple(findings))


CROWDING = Module(key="crowding", label="Crowded screens",
                  about="Are there too many things to press on one screen?",
                  who="people with motor or cognitive disabilities",
                  judge=judge, judge_shot=judge_shot, uses_model=False)
```

Then:

1. Export it from the package (`crowding/__init__.py`: `from a11y_lens.crowding.module import CROWDING`).
2. Add it to `ALL` in [`a11y_lens/modules.py`](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/modules.py).
3. Add the package to the architecture test's lists in mobile-a11y-lens, and to `MODULES`
   and `ALLOWED` in journey's `tests/test_architecture.py`.
4. Write its tests with the fakes in `journey_core/testing.py`: no phone, no model, no network.

That is all. `journey modules` lists it, `journey build APP --with crowding` runs it,
`journey use crowding --png shot.png --tree shot.json` runs it on one screen, and the
dashboard shows its results and offers it in the builder. To put it on the accessibility
scorecard, name the rules its findings bear on (`rules={"crowded": ("2.5.8",)}`); a rule
the scorecard does not know yet is added to `CRITERIA` in `scorecard/card.py`.

A module that calls a model takes it from `tools.model()`, sends one request with a JSON
schema (see `a11y_lens/colors/review.py` for the pattern), and lets `cost_usd` carry the cost.

## Use a module from Python

No builder, no app, no workspace:

```python
from pathlib import Path
from a11y_lens.colors.module import COLOURS
from journey_core.llm import ClaudeCodeLLM
from a11y_lens.module import Shot, Tools

tools = Tools(ClaudeCodeLLM("claude-opus-5-5", "medium"))
result = COLOURS.judge_shot(tools, Shot(png=Path("shot.png").read_bytes()))
print(result.verdict, result.summary)
for finding in result.findings:
    print(finding.severity, finding.kind, finding.where, finding.detail)
```

For a whole journey, build a `Walked` from your own data (each `Step` needs a name, and
the screen and picture the module reads) and call `judge`.

## Lift a module into its own project

1. Copy the module's package and `a11y_lens/module.py`, and depend on mobile-journey-core
   for the screen types, the platform profiles and (if it uses a model) `journey_core.llm`.
2. Rename the imports (`a11y_lens.colors` to the new package's name).
3. Take its tests; their fakes come from `journey_core.testing`.
4. Keep the Apache-2.0 `LICENSE` and the `NOTICE` file with the credit, and a citation
   file pointing back to journey.

In mobile-a11y-lens, depend on the new package and keep the one line in `a11y_lens/modules.py`.
