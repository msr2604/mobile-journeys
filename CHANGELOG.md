# Changelog

## 0.1.0 (2026-11-28)

First public version, created by Mayuresh Raut.

- Research: a mobile app's user journeys from public information, with every cited quote
  checked against its page and an estimate of how many journeys there are in all.
- Source: screens and paths counted from Android and iOS source code, with sign-in,
  internal, unlinked and safety-limited screens left out of scope, each with a reason.
- Explore: an AI agent walks each journey on an Android emulator behind a safety guard
  written in code; a second look checks every "completed" claim.
- Coverage: screens reached and paths taken, measured by the phone itself, never by the
  model.
- Live dashboard, terminal view and a one-file report per run, with each run's model cost.
  While a command runs, the dashboard and `journey status` show its steps (done, now, to
  come), how far the step in hand is, and how it ended, from a record the command keeps.
- Lessons: counted facts from a run turned into suggested changes for a person to decide.
  A lesson must hold for any app on any platform: one that only fits the tested app is
  left out, and each lesson shows how many apps have raised it.
- Model calls through a Claude plan (default) or, opt-in, the Anthropic API.
- Modules: each one question about a walked journey, in a package of its own, following
  one contract (a walked journey or one screenshot in; a verdict, a summary and findings
  out). `journey modules` lists them, `journey build APP --with a,b:variant` runs the ones
  you pick and reuses saved walks, `journey use MODULE --png FILE` runs one on one
  screenshot. The dashboard shows every module's results and writes the build command.
- Accessibility modules: the journey replayed by ear as a screen-reader user would hear
  it (the default) or walked by ear (opt-in); keyboard and switch reach; colour and
  contrast, also in dark mode; the largest text; motion and vanishing messages; plain
  words; and a scorecard against the WCAG 2.2 rules.
- Colours measures, besides text, the contrast of every icon and every text field's edge
  against WCAG's 3 to 1 for the parts of a control, from the pixels.
- Every walk names its theme. The ordinary walk is the light walk: the phone is set to
  light mode (dark for the dark walk), code measures what the app really shows, and the
  agent switches an app that keeps a theme of its own before a journey starts.
- Every walk can start from an emulator snapshot (`journey snapshot save NAME`,
  `JOURNEY_SNAPSHOT`), and a walk made for a module follows the light walk's moves
  instead of asking the model for each one; every replayed move still passes the guard.
- `journey score APP --fill` asks the answer key's open questions one at a time.
- iOS is source-count only: journeys are researched and screens counted from source;
  walking an app is Android only.
- Localization module: the journey walked with the app in another language
  (`localization:fr`): untranslated words, translations that do not fit, placeholders
  shown raw, formats, mirroring for right-to-left languages. Such a walk may press only
  controls the light walk already pressed.
- Your own apps (`apps.toml`) with source from any git repository or folder.
