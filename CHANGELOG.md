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
- Lessons: counted facts from a run turned into suggested changes for a person to decide.
- Model calls through a Claude plan (default) or, opt-in, the Anthropic API.
- Modules: each one question about a walked journey, in a package of its own, following
  one contract (a walked journey or one screenshot in; a verdict, a summary and findings
  out). `journey modules` lists them, `journey build APP --with a,b:variant` runs the ones
  you pick and reuses saved walks, `journey use MODULE --png FILE` runs one on one
  screenshot. The dashboard shows every module's results and writes the build command.
- Accessibility modules: the journey replayed and walked by ear as a screen-reader user
  would; keyboard and switch reach; colour and contrast, also in dark mode and with
  high-contrast text; the largest text; motion and vanishing messages; plain words; and a
  scorecard against the WCAG 2.2 rules.
- Localization module: the journey walked with the app in another language
  (`localization:fr`): untranslated words, translations that do not fit, placeholders
  shown raw, formats, mirroring for right-to-left languages. Such a walk may press only
  controls the plain walk already pressed.
- Your own apps (`apps.toml`) with source from any git repository or folder.
