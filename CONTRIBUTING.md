# Contributing

## Setup

```bash
make setup        # a virtual environment with journey and its dev tools
make check        # lint (ruff), types (mypy --strict), tests (pytest)
```

`make check` is exactly what CI runs, on Python 3.12, 3.13 and 3.14. A change is ready when
it passes.

## How the code is organised

Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) first. The short version:

- Stage logic (`research/`, `explore/`, `coverage/`) depends on interfaces
  (`llm.LLM`, `device.Device`), never on a concrete tool.
- Only `pipeline.py` builds real adapters.
- Screens and paths are counted by the separate
  [mobile-screen-graph](https://github.com/msr2604/mobile-screen-graph) package, reached
  through `source.py` only (a test checks it).
- These boundaries are tests, not only words: `tests/test_architecture.py` reads every
  import and fails when, say, research imports the source reader or the dashboard imports
  a model. It also lists every part and what it may use (`ALLOWED`), so any part can be
  split into its own repository ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), "Parts and
  how to split them"). If a change trips one, move the code rather than loosen the rule.
- The journey list (`journey_core/book/`, in mobile-journey-core) is the only shared state, and every change to it goes through
  `Book`.
- A module (`screenreader/`, `colors/`, `localization/`..., in mobile-a11y-lens) knows the
  contract in `a11y_lens/module.py` and nothing else but the screen types and the platform
  profiles.
  The builder and the dashboard know no module.
- What differs from Android to iOS (how ids are written, the system's own packages,
  dialog ids, widget classes, the back button) lives in `platform/`, one profile each,
  and each UI toolkit's habits in a `Toolkit` of its own there. Generic code asks the
  profile it is handed; `pipeline.py` picks it from the app's platform.
- iOS is source-count only: `research` and `source` work for iOS; everything that walks
  an app drives Android through the `Device` interface.

## Tests

Tests use the fakes in `journey_core/testing.py` (in mobile-journey-core) (a scripted model, a clock you move by hand, a phone
that is a small state machine), not mocks. No test needs the network, an emulator or a
model, and the whole suite runs in a few seconds.

- Name a test for the behaviour it protects: `test_a_completed_journey_cannot_be_removed`.
- A bug fix comes with the test that would have caught it.
- Anything that waits takes its clock or sleep as a parameter, so tests never wait.

The dashboard page has its own tests in `tests/web/` (`make test-web`, Node's built-in
runner: Node 22 or later, and nothing else to install). Without Node they are skipped, as
the picture tests are without Pillow; CI has both and fails if either is missing. Keep `format.js`, `model.js` and `render.js` free of `document`
and `fetch` so they stay testable; anything that touches the page belongs in `app.js`.

## Adding a module

[docs/WRITING_A_MODULE.md](docs/WRITING_A_MODULE.md) has the contract and a complete
example. In short: a
package with a `Module` (a `judge` for a walked journey, a `judge_shot` for one
screenshot, or both) in mobile-a11y-lens, one line in `a11y_lens/modules.py`, its entry in `ALLOWED`, and tests with
fakes. Nothing in the builder, the commands or the dashboard changes. A module's prompt
carries a `VERSION` like the others, and the module passes it as its `version`. A change
to how a module judges bumps its `version`: `journey build` judges again only what an
older version judged, or what was walked again since.

## Documentation

- The top-level README stays short: what journey is, what it gives you, how to start,
  how it is structured. Details live under `docs/`, one subject a page, and nothing is
  said twice.
- Every part has a `README.md` next to its code: what it does, what it takes in, what
  it gives back, how to use it alone. A new part comes with one.
- Prefer a diagram or a table where it is clearer than a paragraph.
- The dashboard shows the short answer first and folds the rest: a number or a verdict
  and one line, with detail one click away. A count of zero is not shown. Before adding
  a line to a view, ask whether every reader needs it at a glance.
- `tests/test_docs.py` fails when a link points nowhere, when a page names a command
  or a file that does not exist, or when the README grows past its limit.

## Changing what the agents are told

Prompts live in `journey_finder/prompts.py` and `journey_walker/explore/prompts.py` (in mobile-journey-finder and mobile-journey-walker). Bump `VERSION` in the file
when the wording changes; every run records the version that produced it.

## Settings

Defaults are in `config.py`; each has a `JOURNEY_*` environment variable. For example
`JOURNEY_SETTLE_SECONDS=0` turns off the wait for a screen to stop changing.

## Acting on a lesson

`journey lessons` lists suggestions filed from past runs. To carry one out: accept it,
make the change with a test, bump the prompt `VERSION` if wording changed, then mark it
`journey lessons done ID`. The lesson's own "test" line says what a later run should show.

Carry a lesson out the way it is written: for every app and both platforms. Do not add a
rule for one app's screen, label or id, even when one app is where the problem showed. A
lesson marked "seen in 1 app only so far" deserves a harder look before it is accepted;
its "beyond this app" line is the argument that it is general.

## A new kind of app

Each new way of building an app (a UI toolkit, a navigation library, a text module) has so
far needed changes to the source readers before its numbers meant anything. Before
trusting a new app's source count or coverage:

- Check that the other apps count exactly as before: compare screens and paths, not only
  totals.
- Look at a sample of the walk's screenshots by hand (50 or so) and check which screen
  coverage says each one is. A screen named wrongly matters more than one left unknown.
- Try a change to how the phone is driven on a short walk you watch before a long one,
  and time one journey before estimating a long run.

## Changing what telemetry records

A new field in an event goes in two places on purpose: its dataclass in
`telemetry/schema.py` and its kind's allowlist in `telemetry/redact.py` (a test fails when
they differ), with a line in [docs/TELEMETRY.md](docs/TELEMETRY.md). A field that names an
app, a journey, a person or a screen's content is never added. Bump the kind's `VERSION`
when its body changes.

## Changing the safety rules

The words are in `journey_walker/safety/rules.py`, the logic in `journey_walker/safety/guard.py` (in mobile-journey-walker), and which packages are
the system's own (and how a dialog is named) in each platform's profile in `platform/`.
Loosening a rule needs a test showing what is now allowed and a line in
[docs/SAFETY.md](docs/SAFETY.md) saying why. Rules are never moved from code into a prompt.

## Adding an app

Add a block to `src/journey/catalog.toml`. If some of its screens need an account and the
generic rules miss them, add a `scope_rule` with a pattern and the reason.

## Releasing

[RELEASING.md](RELEASING.md) has the steps for a new version and the one-time setup behind
them (PyPI, the release archive, the traffic token). The version is written in
`src/journey/__init__.py`, `CITATION.cff` and `CHANGELOG.md`; a test fails when they
disagree.

## Licensing of contributions

journey was created by Mayuresh Raut and is licensed under the Apache License 2.0. By
opening a pull request you agree that your contribution is licensed the same way. Keep the
[NOTICE](NOTICE) file and the credit in it intact; add yourself to the pull request
description, and notable contributions are named in the [changelog](CHANGELOG.md).
