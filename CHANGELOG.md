# Changelog

## Unreleased

- **Two pictures are gone from the docs.** They still showed accessibility results for
  Wikipedia that `docs/EXAMPLE.md` had withdrawn, because many blamed the app for what a check
  got wrong.
- How an app is put back between tasks is now written once, in mobile-journey-walker. A walk
  does the same as before.
- Three pages said journey never installs an app. It installs a build you gave it, and only
  that. Another said look-alike letters get past the guard: Cyrillic and Greek ones do not.
- A map of the packages, with one line on when to use which. mobile-app-depot is on it.
- The start is `pip install "mobile-journeys[fast]"`. A clone is only for changing the code.
- The README and its picture say that iOS apps are walked too, on a simulator, and why it
  names two versions of WCAG.
- The WCAG report says what it counts as large text in the contrast rule: from 18 dp.

## 0.5.1 (2026-12-29)

- The dashboard counts a second walk of the same tasks from zero. It used to count the
  results of the earlier walk as done.

## 0.5.0 (2026-12-29)

- **A WCAG 2.1 AA report.** `journey wcag APP` writes one HTML file (or .md, .json) with all
  50 rules of WCAG 2.1 Level A and AA, the standard the U.S. ADA Title II rule names: what
  was found, with pictures, and what a person must still check. Android and iOS.

- **From an app to its report in one command.** `journey check FILE` (or an app journey knows)
  finds the app's main tasks, walks the 20 most important, checks the screens and writes the
  WCAG 2.1 AA report. It shows the likely time and cost first and asks. Android and iOS (a
  build made for the simulator). Run it again to carry on after a pause.
- The WCAG report says how many of the app's known tasks it covers.
- **What to fix, on top of the WCAG report.** The same problem seen on many screens is one
  line, with how many screens and tasks show it. A model says which findings are the same;
  none is dropped, and no rule's answer changes. `journey check` does it itself, `journey
  wcag APP --merge` does it for results you have.
- **Better walks and fewer mistakes**, from walker 0.4 and a11y-lens 0.4: a walk opens a
  bottom sheet, knows when a button lies under another, and may open a trip that shows its
  fare (never buy it). A faint hint in a search field is caught. Older results are judged
  again at the next `journey check` or `journey build`, which uses the model.

## 0.4.0 (2026-12-22)

- **Apps from their builds.** `journey add FILE` or `journey add PACKAGE --from STORE`
  keeps an Android build, adds the app if it is new, and installs it when a walk needs
  it. No source is needed. Uses the new mobile-app-depot package.
- **iOS apps from their builds.** `journey add BUNDLE --platform ios --from app-store`
  (or an `.ipa`) keeps an iOS build, through your own ipatool sign-in. App Store builds
  run on a real iPhone only, where walks are switched off for now, so they can be kept and
  installed but not walked. A `.app` built for the simulator is walked on a simulator.
- **The newest kept build is the one walked.** A phone with an older version gets the kept
  one installed over it, and each walk says which build it walks. An app is never removed
  or put back to an older version for you.
- **An empty list is no dead end.** When research finds no journeys, the walk looks around
  the app, adds what it finds and walks that.
- `journey add` no longer loses apps when several run at once or the disk is full, knows
  the platform from the store, makes one app of the Android and iOS versions with the same
  name, and says when a build has extra data that is not installed.
- Needs the next mobile-app-depot (after 0.2.0).
- **The dashboard no longer calls an app "hard to use" for one problem.** Every journey
  starts on the same screen, so one moving banner there was counted in all of them. It now
  says "1 problem, met in 56 journeys". It also says which version of the app was tested,
  and warns when the results mix two.
- A finding from a dark, large-text or other-language picture names the screen the picture
  shows, which could be another one of the same kind.
- **The example page has no accessibility findings for now.** A review found that many came
  from mistakes in the checks. Build the modules again (`journey build APP --rejudge
  --no-walk`) to judge your saved walks with the corrected ones. The page also says how
  many journeys were really walked, and gives every app's coverage.
- `make bench` leaves out answer keys that say yes to everything: they test nothing.

## 0.3.1 (2026-12-15)

- **A plainer dashboard.** The Now view answers first: who has trouble with the app, the
  biggest problems, then the run's details. Issues are grouped by who they affect.
- **iOS coverage.** A walk's screens are matched to the source by their words while the
  app is in front. Needs mobile-screen-graph 0.4.1, which reads the words of UIKit
  screens.
- **iOS second pass.** Dark mode, large text and motion are captured on iOS too.
  Other languages stay Android only, and say why. Needs mobile-journey-walker 0.2.1.
- **iOS walk by ear.** The `by-ear` module walks iOS too: the agent hears each screen as
  read in VoiceOver's words (iOS roles), with no picture.
- Docs: new dashboard screenshots.

## 0.3.0 (2026-12-14)

- **iOS walks.** `explore` and `run` walk an app on a booted iOS simulator with
  `--platform ios`. iOS has no snapshots, and captures during a walk stay Android only.
  Needs walker 0.2.0 and core 0.1.3.
- Through walker 0.2.0, the guard lets "Next" past a page that only names a policy and
  opens a menu row that only lists its items, and the model is told how to give a
  no-location map app a place to start.

## 0.2.3 (2026-12-11)

- Needs the newest sister packages, for their fixes: core 0.1.2, finder 0.1.2, walker
  0.1.2, a11y-lens 0.2.1 and screen-graph 0.4.0.

- **Shorter, plainer docs.** Long pages are split into short ones, each with a table,
  diagram or real output. New pages: what leaves your machine, responsible use,
  troubleshooting, settings and files. The docs now say the walk is by sight, from
  screenshots.

- **Coverage says "unavailable" when an app has no source.** The dashboard tile and
  `journey status` say so in words, where before the number was just missing.

Safety:

- A walk from a snapshot on a phone that has an account, or whose accounts could not be
  read, refuses to delete or clear (as before), and now says why: one line when the walk
  starts, and `deletes` in `run.json`. The account warning and `journey doctor` no longer
  say that deletes there are real. `docs/SAFETY.md` gives the real rule (a snapshot and a
  phone with no account), and says what the check cannot see: an app signed in to its own
  service with no account on the phone.

The scorecard:

- A finding is counted once again, however many screens or journeys show it. 0.2.2
  counted it once per screen name, and a screen's name is the walk's own free text, so
  one nameless button could count 37 times. The number of journeys stays beside it.
- "No problem found" needs every completed journey of the list, not only those that
  already have a result: `journey build APP --journey ID` no longer speaks for the whole
  app.
- "Checks run" lists every module that ran at all. One that judged only some journeys
  says how far it got ("motion (41 of 42 journeys)"), and so does each rule it leaves
  "not checked", in the table and on the dashboard.
- `docs/EXAMPLE.md` has the numbers these rules give.

Results and scoring:

- The dashboard shows results saved before 0.2.2 as "no problem found", not "passes".
- `journey score --init` and `--fill` leave an old "shown" answer that names no walk as
  it is: it is asked again, not counted for today's walk. An answer still open follows
  the newest walk, as before.

How a command ends:

- A walk that stops at a sign-in wall on the first screens, with no journey walked, ends
  as failed (exit code 1), not as done.
- A second Ctrl-C is recorded as stopped, and a walk that was killed as failed.
- `journey run` says, in its help and in its last line, that it does not run the
  accessibility checks, and names the command that does: `journey build APP`.

Telemetry:

- An own app's label (`app-` and 12 characters) is recorded as it was made. 0.2.2
  replaced every one with `[token]`.
- An event is added, and the file trimmed, under one lock, so several commands ending
  together each keep their event.
- Ctrl-C during a send gives the send up at once. It never prints a traceback or changes
  the command's exit code.

Lessons:

- Once two apps share a lesson, its wording is fixed: a different proposal from either
  app is a new lesson. Before, the app that joined could still rewrite it.

Settings:

- `JOURNEY_BACKEND` is read the way the sister tools read it (`journey_core.llm`): `API`
  means `api`, an empty value means the default, and the API backend says at once when
  its library or key is missing.

Housekeeping:

- The daily `traffic` workflow and its script are gone: its work is done elsewhere.
- The architecture test no longer has rules about parts that moved to other packages,
  and refuses a rule that would look at no file. Tests sit in the file for their topic.

## 0.2.2 (2026-12-10)

- Needs the newest sister packages, for their safety and reading fixes: core 0.1.1,
  finder 0.1.1, walker 0.1.1, a11y-lens 0.2.0 and screen-graph 0.3.1.
- CI also runs once with every sister package at the lowest version the pins allow.
- Tests no longer depend on how core words an unknown-journey refusal, only on
  journey's own hint in it.
- `make version V=x.y.z` writes a new version everywhere it is written, in one go.
- Each journey starts with the guard's memory of typed text cleared, as the app's data
  is.

Fixes from a fourth review:

- A quiet end to research ("no new journey in 2 rounds in a row") counts as done, not
  failed, so `journey run` goes on to the walk. Only "failed ... in a row" and "no answer
  ... in a row" are failures.
- The scorecard says "no problem found" only when a module judged every journey and the
  model answered for every screen; otherwise the rule is "not checked". The same finding
  on two screens counts as two.
- `journey score --init` records which walk a "shown" answer is about, so an answer filled
  in by hand is scored (and asked again after a new walk).
- `explore` hands its model to the lessons too; a `journey stop` during an early stage of
  `build` stops the build; `build --with walk --no-walk` does not walk.
- Telemetry: a collector on this machine is reached without the system proxy; a send is
  cut off at its time limit however slowly the reply comes; the telemetry folder always
  has a `.gitignore`; home folders with spaces and short tokens are scrubbed;
  `events.jsonl` stays under 1 MB (the older half is dropped).
- Lessons: another app's different proposal is a lesson of its own, not a rewrite of
  the open one ("seen in 2 apps" means two apps asked for the same change). A damaged
  `lessons.json` is a clear error, and the file is changed under a lock.
- A real verdict is kept when its walk folder is gone and no phone is there to walk
  again.
- Coverage: two screens seen only by their words make no path between them.
- A clean result now says "no problem found", never "passes" (with a11y-lens 0.2.0): an
  automated check can show a rule is broken, never that it is met. Results saved earlier
  are read in the new words.
- Deleting and clearing are allowed only from a snapshot on a phone with no account
  (before: a snapshot alone was enough in journey's own walks).
- The citation uses the all-versions DOI until a release has its own; `make version`
  does the same. SAFETY.md lists everything the dashboard serves.

## 0.2.1 (2026-12-09)

Not released on its own: these changes went out with 0.2.2.

Fixes from a review of 0.2.0.

- `journey stop` is kept: a stop asked while `journey run` or `journey build` was in an
  earlier stage ends the command there. The walk no longer clears it and starts, and the
  source is not counted after research was stopped.
- A damaged or old `source.json` no longer crashes the end of a walk. The run gets its
  report without coverage numbers, the dashboard shows the app without them, and the
  message says to run `journey analyze` again.
- Without `JOURNEY_HOME`, journey looks for its `workspace` folder in the current folder
  and the ones above it, like git. `journey stop` and `journey serve` from a sub-folder
  use the right workspace, and no stray `workspace/` is made inside the source tree.
  `serve` says so when its workspace does not exist.
- Settings that cannot work (NaN, infinite or negative times, zero moves) are refused
  with the setting's name.
- `journey snapshot save` refuses while a walk, run or build is using the phone.
- Telemetry no longer reports an older run when a walk fails before its run starts, and
  keeps a model's name (`claude-sonnet-4-5-20250929`) whole instead of taking its date out
  as a number.
- Dashboard: never runs two polling loops at once; the builder's command carries
  `--platform` for an iOS app; a change to any of the five sister packages counts as new
  code; unchanged files are not read again on every refresh; a damaged journey list is
  named in words.
- Scorecard rows stay on one line when a finding's text has a line break.
- Docs name files where they now live, in the sister packages, and a test checks every
  file and module the docs name. Sister package versions are capped below their next
  minor version.

## 0.2.0 (2026-12-08)

journey is now split into five small packages. Each one is on PyPI and runs on its own,
and journey installs and uses all of them. Using journey stays the same.

| Package | What it does |
|---|---|
| [mobile-journey-core](https://github.com/msr2604/mobile-journey-core) | the shared parts: the journey list, the folder layout, screen types, model calls, the step log |
| [mobile-journey-finder](https://github.com/msr2604/mobile-journey-finder) | finds an app's journeys from public information (`journey-finder`) |
| [mobile-screen-graph](https://github.com/msr2604/mobile-screen-graph) | counts screens and paths from source code (`screen-graph`) |
| [mobile-journey-walker](https://github.com/msr2604/mobile-journey-walker) | walks the journeys on an emulator, behind the guard (`journey-walker`) |
| [mobile-a11y-lens](https://github.com/msr2604/mobile-a11y-lens) | the seven accessibility checks (`a11y-lens`) |

- Screen counting comes from mobile-screen-graph (0.2.0 or newer); the counts match the
  old counter on all 12 saved app maps.
- The pipeline, builder, scorecard, coverage, live dashboard, lessons and telemetry stay
  in journey.
- The architecture test treats the five packages as parts of journey, so the layer rules
  still hold across them.

## 0.1.0 (2026-12-07)

First public version, created by Mayuresh Raut.

What changed while it was prepared comes first, then everything in it.

### Safety guard
- In an app with no account, a hard word that is only in what the walk really typed and
  the app shows back as a part of its own (a to-do row "to-do: Buy milk") no longer makes
  its row refused. Typed text running on into other words ("Rate this app" after typing
  "rate this"), a piece of a word, one typed word, or another part that says a hard word
  is still refused.
- The walking agent is told up front what the guard always refuses (installing,
  attaching, recording, Paste, deleting where the run cannot put it back), and to end a
  journey after one refusal instead of trying again.
- In an app with no account (`account: none`), "Save changes" may be pressed: the edit
  stays on the phone and the app's data is cleared between journeys. A label that says
  more ("Save changes and publish") is judged by the rest. Everywhere else it is still
  never pressed.
- A swipe that starts on the on-screen keyboard is refused, as a tap there is.
- The guard judges the control the model picked and every tappable control under the
  point, so a small link cannot hide a "Publish" button.
- Nothing is tapped, swiped or typed while another app is in front, or where a
  notification or pop-up lies over the app.
- "Slide to pay" and other slide-to-act controls are judged by their words; swipes never
  start on another app or in a system dialog.
- A yes-button under an agreement, a cookie notice, or a question about signing in,
  paying, ordering, calling, sharing or making public is refused.
- "Paste", "Autofill" and a long press on a text field are refused.
- More money, account, publishing, store and grant words; prices in more currencies;
  delete words in a few languages. "Do not consent" stays allowed.
- Password and code fields stay refused whatever was typed before; Enter only in a field
  whose own id, kind or hint says search.
- A walk on a phone with an account warns once and records it in run.json; `journey
  doctor` says it too.
- After each reset between journeys, the app's language is checked and set back, or the
  walk stops.
- A second Ctrl-C while settings are put back no longer leaves large text or dark mode
  on; NUL in typed text no longer crashes a walk.

### Accessibility modules and scorecard
- A failing rule says how many of its findings fail and how many are only to look at
  ("1 fail, 108 to look at"), and shows a failing example first.
- A screen-reader step where the listener picked nothing, or was unsure, is "not
  checked", not "blocked". Web content inside an app is not judged, and the result says so.
- Target size no longer reports rows cut off by their list, links inside text, or map pins.
- A switch in a named settings row is no longer "unlabeled"; a text field is named by its
  hint; only nameless pictures are 1.1.1.
- Motion keeps every watched screen, so messages that vanish now show up; one finding
  counts once per journey.
- Layout: "text did not grow" measured from box heights is gone; text that stayed small is
  "to look at".
- Colours: findings stay with the screen they are about; light screens in a dark walk are
  not judged as dark; bars and pictures are not text; a field with no edge of its own is
  not failed; "vanishes" is off the card; the summary says how many texts were measured.
- Words: only an unclear input error counts for 3.3.3, and only words shown on screen are
  judged.
- The scorecard counts different findings; 2.4.3 and 3.2.4 leave it; a by-ear walk that
  "found no way on" is "to look at".
- Module versions: screenreader-2, by-ear 2, keys 2, colours-4, layout-2, motion 2,
  words-2. The keys module no longer claims to judge switch access.

### Runs and builds
- A second pass, or any walk that follows a saved one, warns when the app on the phone
  is another build than the light walk it follows.
- `journey build` and `journey scorecard` warn when the results come from more than one
  build of the app; each result says the build it was judged on.
- A `journey stop` asked while a build is still planning is kept: its first walk no
  longer clears it as left over.
- A walk made again that does not reach a journey keeps its real result; it is never
  turned into "not checked".
- A stopped or failed explore carries on when run again: interrupted journeys, and ones
  whose second look could not be made, are walked again.
- Results of journeys that are no longer completed stay in results.json but no longer
  count in the scorecard, dashboard, report or stale warning.
- The out-of-date warning names the `--with` list that clears it.
- A second pass cut short is made again; a newer walk that ran out of moves is no longer
  redone on every build.
- `journey build` exits 1 when a walk gave up; `journey stop` also stops judging, and says
  when nothing is running.
- `explore --journey` keeps a journey's verdict until its walk starts, and its run is not
  shown as the latest full run.
- `journey affected` matches `./a/../b` and full paths, and refuses `--diff` with one
  version.
- `journey score` grades a "shown" answer only against the walk it was about, and
  `--fill` no longer shows the second look's verdict first.

### Source counting and research
- Research never reads a copy of a code host's page: an address that names a blocked site
  in its path (an archive, a reader proxy, also written escaped) is refused, and reader
  proxies and translation proxies are blocked sites.
- Tidy-up after a research round removes only a journey it names as a duplicate of one
  that stays, and never takes a journey out of scope.
- Source counts read only the phone app: watch, TV, car, widget, App Clip and extension
  folders are left out, and the map's notes name them.
- A hosting controller and the SwiftUI view it shows count as one screen. Compose
  destinations named `X.ROUTE` keep their own names. JavaScript imports are read in code
  without semicolons.
- The sign-in rule decides only on plain checks; where it cannot tell, the path stays in
  scope.
- A quote counts as found only with three or more whole words in the text a reader sees.
- robots.txt is respected on every redirect, and a site that hides it is not read; pages
  have a total time limit and git commands a timeout.
- apps.toml mistakes and wrong clone folders give clear errors instead of tracebacks or
  wrong source.
- One research reply can take at most two journeys off the list.
- The model call no longer receives environment variables that hold keys, tokens or
  passwords.

### Dashboard, report and telemetry
- The dashboard shows your own notes: markdown files in the workspace's `pages/` folder
  become extra tabs (a roadmap, a to-do list). They stay on your machine.
- The dashboard sends a content policy and cannot be framed by other sites; the report
  carries the same policy. A thumbnail that links outside the workspace is not served;
  two numbers on the page are escaped.
- An earlier run opened from Runs shows only what its log proves, and only the journeys
  it knew. "About N left" on a walk that goes on from an earlier one is realistic.
- The "journeys found: X of about Y" estimate is hidden once the list has more journeys
  than it estimated.
- The coverage sheet scrolls by keyboard; old pictures stay readable; the focus ring shows
  in overlays; `journey watch` drops control characters.
- A report says to pass on the whole `runs/` folder with it.
- Telemetry never turns a command that worked into a failure; damaged lines in its record
  are skipped. The first time journey records its own use it says so once, and a
  workspace it makes is never committed by mistake.
- A send to your endpoint never follows a redirect, waits at most 3 seconds in all, and
  stops for the rest of a command after one failure.
- Your own app's name in telemetry is hashed with a secret that is never sent;
  docs/TELEMETRY.md lists every field that is sent.

### Project
- NOTICE credits the Wikipedia screens used in tests and pictures.
- The release job pins its build tools.
- `journey doctor` no longer tells you to pass a `--serial` it does not take.

### Docs
- Six built-in apps, not ten. The README says what journey does not do: Android emulator
  only, signed out, English, macOS and Linux, needs Claude, what a run costs.
- Getting started names the emulator image, `adb` on `PATH`, the order of setup, the
  second terminal for `journey serve`, where the workspace is, and real times and costs.
- The Wikipedia example drops its stale scorecard and the answer-key claims, and says the
  coverage is from 5 walks. The scorecard will be added back once the walks are judged
  again.
- What journey checks of itself is stated plainly: the answer key is one person's check,
  and few cited quotes are found on their page.
- New: using journey on someone else's app (SAFETY.md), and a note on the Claude plan
  backend and Anthropic's terms (GETTING_STARTED.md).

### Everything in the first version

- Research: a mobile app's user journeys from public information, with every cited quote
  checked against its page and an estimate of how many journeys there are in all. A quote
  not found on its page is put right during research: after each round, at most one extra
  call shows the model the page's own text nearest each such quote (each quote once, up
  to 12 per call), and it copies the right words or drops the citation; code keeps new
  words only if they are on the page (research prompts `research-5`).
- Source: screens and paths counted from Android and iOS source code, with sign-in,
  internal, unlinked and safety-limited screens left out of scope, each with a reason.
- Explore: an AI agent walks each journey on an Android emulator behind a safety guard
  written in code; a second look checks every "completed" claim.
- Coverage: screens reached and paths taken, measured by the phone itself, never by the
  model.
- Coverage is the app's, not the latest run's: every walk of its journey list on the
  same app version, all together ("across N walks"); a run opened by name shows its own.
- Live dashboard, terminal view and a one-file report per run, with each run's model cost.
  The dashboard has three views: Now (what is running, the phone's latest screen), Runs
  (every run so far, any of which can be opened) and Issues (one row per kind of problem).
  While a command runs, the dashboard and `journey status` show its steps (done, now, to
  come), how far the step in hand is, and how it ended, from a record the command keeps.
- Lessons: counted facts from a run turned into suggested changes for a person to decide.
  A lesson must hold for any app on any platform: one that only fits the tested app is
  left out, and each lesson shows how many apps have raised it.
- Model calls through a Claude plan (default) or, opt-in, the Anthropic API.
- On the Claude plan, research's web searches leave out source-code and app-download
  sites too: a hook of journey's own adds them to every search's blocked sites, and a
  search is refused if the hook cannot run (Claude Code 2.1.295 or later). Sites that copy
  a code host (a mirror of the repository) are blocked like the host itself.
- The guard knows a text field by a hint drawn inside it as text of its own, as a Compose
  search bar draws one, so Enter may be pressed in such a search field; never in one whose
  hint says it is for something else, and never because of what was typed.
- Every walk is made in English, the language the safety guard reads: before a walk
  starts (and before `journey run` spends anything on research), a phone or app set to
  another language is refused, with what to change.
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
- Colours files what the model sees under the right WCAG 2.2 rule: the model says whether
  something faint is text (1.4.3 Contrast (Minimum)) or an icon or outline (1.4.11
  Non-text Contrast), and something that vanishes once its colour is gone is filed under
  1.4.1 Use of Color, not 1.4.11. Faint things in reviews saved before this stay under
  1.4.11.
- Colours finds a text field's underline where it is drawn, also a few pixels above the
  bottom of the field as a classic Android field draws it, and measures the field's hint
  above that line, so the line is not taken for the hint's letters or makes it look like
  large text. When a drawer, bottom sheet or dialog is open, text on the page beneath,
  which may be under a shade with no element of its own, can pass but is never failed.
- Largest text says, from code alone, when a control the journey used is no longer on
  the screen at 200%. The scorecard says it is evidence on its rules, not a claim of
  conformance.
- The agent is told to bring a journey's result onto the screen before it says
  "completed". The second look is made at once, while that screen is still there: when it
  does not see the result, the agent is told why and has 3 more moves to show it, once.
- Before the walks, the agent looks in Settings and the overflow menus, changing nothing,
  and adds the journeys it finds there that the list lacks.
- The lesson about screens that are still changing counts only screens that had not come
  to rest when the wait for them ran out: a screen glanced at again during the wait is the
  wait working.
- A module judges the pictures a second pass kept, never a walk under a setting left over
  from before second passes existed; and each journey's material is looked up once every
  walk of the build is made.
- After the look in Settings and menus, a run that started from a snapshot loads it
  again, so a setting switched in that look cannot carry into the walks.
- Lessons count cited sources on source-code hosts, which are never opened, as a signal
  of their own with the top hosts, and no longer count them in "quotes not found".
- Each module result says which walk it was judged on, and when: "Judged on the second
  pass of Nov 29, 10:26 AM". A result judged on a walk older than the journey's light
  walk, or with a newer walk of its kind saved, is out of date: the journey page and Issues
  say "out of date: build again", and `journey build` and `journey scorecard` end with a
  one-line warning on stderr.
- `journey build --with` a kind the second pass captures makes a new second pass when the
  saved one is older than the journey's light walk (`--no-walk`: judged, and out of date).
- The README works as the package's page on PyPI too: its links are full addresses and
  its diagram is a picture. Research's blocked sites are blocked with their subdomains.
- The guard never taps the on-screen keyboard, reads labels in one form (full-width
  letters, hidden characters, accents), reads a button drawn in pieces and an id that
  says money or accounts, knows prices with the currency on either side, refuses long
  numbers however they are spaced, and knows a field for a password or a code by what
  it calls itself. Code never presses a control a second time after a capture; a phone
  that cannot be put back ends the walk; `journey stop` ends the whole command.
- The scorecard tells "fails" (a finding that breaks a rule) from "to look at" (one a
  person should judge). A long press is no longer laid against 2.5.1, nor a message that
  goes away against 4.1.3.
- Rules settled against the WCAG 2.2 Understanding documents: a sideways swipe only a
  finger can make counts on 2.1.1 Keyboard as well as 2.5.1 Pointer Gestures; an unclear
  error counts on 3.3.3 Error Suggestion (AA), which every one of them leaves unmet,
  rather than 3.3.1, which only some do. States that look alike and what vanishes once
  its colour is gone stay under 1.4.1 alone, controls with one name under 2.4.6, and a
  screen whose text did not grow under 1.4.4.
- Motion reads how long a screen moved off the clock and watches a slow carousel long
  enough to say. Contrast is compared as measured, large text is told by the font's size
  whatever the letters, and a small target with room around it does not break 2.5.8.
- The dashboard shows a command as running only while it is: by a lock the command
  holds, never by a file that changed lately or a process id another process may get.
  A run is "running" only when the running command is making it, a run that never
  finished no longer counts its hours, a saved report asks no server, one picture that
  cannot be drawn does not end the updates, and coming back to a list lands where one
  was.
- The second pass keeps to its recipe: after the model stepped in it finds its place
  again from the screen in front, a move that missed stays the move in hand, a move the
  model made itself is not made twice, and a wait or a restart is made again as it was.
  Looking around has a budget for the run, and a wrong `--capture` or language is
  refused before anything is spent. A screen is the same screen with nearly all the same
  ids, as for the pictures kept of it; the pass does not find out again the theme the
  light walk measured; and a replayed move is not made sooner than four seconds after
  the move before it.
- Code checks that a setting took: dark pictures that are light are "not checked", and
  a screen where no text grew at the largest size is a finding.
- The walk is a light walk: the phone is set to light mode, code measures what the app
  really shows, and the agent switches an app that keeps a dark theme of its own before a
  journey starts.
- One walk and one second pass: the agent walks each journey once, in light mode. A
  second pass follows the saved route and keeps each screen in dark mode, with the largest
  text and in any language asked for, and watches it for motion. Nothing is pressed while
  the phone is switched, so no journey is walked for a setting, and none in a language the
  guard cannot read.
- Every walk can start from an emulator snapshot (`journey snapshot save NAME`,
  `JOURNEY_SNAPSHOT`), and a walk made again follows the saved walk's moves instead of
  asking the model for each one; every replayed move still passes the guard.
- `journey score APP --fill` asks the answer key's open questions one at a time.
- iOS is source-count only: journeys are researched and screens counted from source;
  walking an app is Android only.
- Localization module: each screen of a journey shown in another language
  (`localization:fr`): untranslated words, translations that do not fit, placeholders
  shown raw, formats, mirroring for right-to-left languages.
- Your own apps (`apps.toml`) with source from any git repository or folder.
- The source count keeps the app's start screen in scope when only sign-in screens lead
  back to it, reads a superclass after a lambda type (`(Int) -> Unit`) or a `:` at the
  end of a line, an annotated class on one line, and a Compose destination named
  `Screen.Home.route`; a manifest activity with a library base class is a screen (said in
  a note), and an `<activity-alias>` is no longer read as an activity.
- The source count follows Compose navigation through the app's own functions: a screen
  function a destination draws, an extension that always goes to one place, a wrapper
  handed the route, and an Intent that carries a route to the host activity. A call to a
  function is credited to the destination it is made from.
- Coverage sees Compose destinations by their text. The source map lists, for each
  destination, the words only it draws (string resources and on-screen literals its code
  uses, through the functions it calls, that no other destination and no code outside the
  destinations uses); a step whose saved screen shows one of them saw that destination.
  No match is "not known", never a guess. Screens seen this way are listed apart
  (`reached_by_text`), and only a destination with no words of its own is still left out
  as "unseen". Checked on 52 hand-labelled OneBusAway screenshots (38 named, all rightly;
  14 not known) and on Wikipedia (no screen named wrongly). Source maps made before this
  have no words: run `journey analyze` again.
- The source count has one reader for each UI toolkit, each in its own package: Android
  views, Jetpack Compose, UIKit and SwiftUI (React Native has its place and says it is not
  read yet). An app's `framework` in the catalog picks them: `native` (both of the
  platform's own), `native-views`, `native-compose`, `uikit`, `swiftui`, `flutter`,
  `react-native` or `compose-multiplatform`; a misspelt one is an error that lists these.
  Wikipedia and OneBusAway count the same as before.
- Coverage tells any screen the phone does not name by its own words, not only a Compose
  destination, and reads a saved screen through the screen types.
- A Flutter reader: screens are widgets shown as routes (GoRouter, page routes, named
  routes, `home:`), paths are the navigation calls in the code each screen runs, and each
  screen's own words come from its literals and the app's ARB file. What it cannot read is
  said in the notes. Open Food Facts: 69 screens, 237 paths, 52 screens in scope.
- Seen by its own words names fewer wrong screens. Words are compared with their case
  (a server's "Nutrient levels" is not the app's "Nutrient Levels"). At one step, a screen
  seen by a single word gives way to another seen by more words (the app's start screen,
  often the frame around the others, is left out of this), and in the rest of that walk
  the word is not trusted again for its screen. The Flutter reader keeps two classes of
  one name in two files apart (`onboarding/PreferencesPage`), following imports to tell
  which one a file means, and reads a page handed to a navigation wrapper (a tile whose
  page route shows the widget it is handed) as a screen of its own. On a hand check of an
  Open Food Facts walk, wrong names fell from 59 of 203 to 2 of 110 (start screen left
  out); OneBusAway and Wikipedia name exactly what they did before. Open Food Facts now
  reads as 78 screens, 253 paths, 58 in scope. Source maps made before this keep the old
  names: run `journey analyze` again.
- A React Native reader: screens are route names tied to a component (React Navigation
  elements and objects, react-native-navigation, an app's own route table or `switch`),
  paths are the calls that hand a route name on in the code each screen runs (helpers
  followed through imports), the start screen is the app's default route or the top
  navigator's first, and each screen's own words come from its text elements, titles and
  translated words (English locale JSON or `.po`). What it cannot read is said in the
  notes. Joplin: 21 screens, 159 paths, 16 screens in scope, all 21 with words of their
  own, on both platforms.
- Research: two quotes from one page each get their own verdict; a cited page on a
  source-code host is never opened by the quote check ("blocked"); "duplicate of" is read
  however it is written, and two journeys named as each other's duplicate are never both
  removed; sightings and kept replies are numbered on from the last research.
- An update that fills required fields with blanks (`needs_account: false`,
  `importance: 0`) no longer brings an account-only journey into scope or resets its
  importance.
- Lessons: reflecting twice on one run counts it once, a new proposal after a decision is
  filed as its own lesson, and `journey reflect` says how many lessons are new.
- On the Anthropic API, a call's cost includes its web searches, and each part is priced
  as the model that answered it.
- The second pass spends less on screens that a switch of setting closes (a menu, a
  contents panel, a find bar): once one picture shows another screen, the other settings
  are not switched for it; and when a named control's menu or panel closed back to the
  screen it was opened on, what the same control opens is not photographed again
  anywhere in the walk, so no move is spent opening it a second time; a bar that closed
  over a screen (find in article) is known by its own ids, and not photographed again
  after the next move inside it. After the pictures, the next move waits up to ten
  seconds for the app to finish drawing the screen again.
- Each run records how long the phone took to read its screen: every read (elements and
  screenshot) is timed in the step log, and the run's record keeps the median, the slowest
  1 in 10 and the count (`screen_reads`), for the full run, walks made for modules and the
  second pass. The dashboard's "More numbers" and `journey status` show it in one line and
  say when it is slow; a median over 3 s is a lesson signal (`slow_screen_reads`), so
  `journey reflect` can suggest checking what else is running on the machine. Runs saved
  before this show nothing.
- The simulated screen reader was measured against TalkBack on 20 native Wikipedia
  screens: it makes 249 of TalkBack's 250 stops (240 before), 97% under the same name
  (89% before), in the same order, and no stop TalkBack does not make (11 before). Text
  inside a control with a name of its own is no longer a stop; a focusable part of a row
  is a stop of its own and not in the row's name; a scroll view is not a stop; a Compose
  card in a same-size outer box is one stop; a small control floating over a map or a
  list is not counted as an order jump. The recorded screens are test data, and what is
  not modelled (web content, headings, TalkBack's hints) is listed in the screen reader's
  README.
- Every GitHub action the workflows use is pinned to the commit of its release (the version
  is kept in a comment), so a moved tag cannot change what runs.
- A screen that is alive (a vehicle moving on a map, a countdown ticking) counts as at
  rest when its structure holds still: the same elements and labels at about the same
  places, with numbers that tick and moves inside a small area let pass. Before a tap the
  control picked must still be there with the same label and about the same bounds; it is
  tapped where it is now, and nothing is held back for a change elsewhere on the screen.
- A control whose tap or long press changed nothing is not pressed again on the same
  screen: the agent is told so in its rules and, if it tries, the move is refused with the
  reason, until the screen changes (explore prompts `explore-11`). Lessons count such
  repeats.
- The agent can empty a text field that holds an old or wrong value (`clear`), then type
  the right one. The guard allows it only in a field of the app under test where typing
  is allowed, never in one for a password, a code or a card, and nothing is sent (explore
  prompts `explore-12`).
- A walk that stops short names one reason from a fixed set (the guard, another app took
  over, missing data, a precondition not met, the feature not found, no progress, the move
  budget, an app error, or sign-in, payment and publishing) with a sentence on what
  exactly (`stop_note`, a new field a journey list saved before loads without). "other"
  is kept for what none fits and always comes with that sentence. The terminal counts the
  reasons, the dashboard's Issues view groups the walks that stopped short by reason, and
  lessons count how often "other" was used (explore prompts `explore-13`).
- Research writes down what a journey depends on when a source says so: a region or
  language, a kind of account, a feature flag or experimental setting, hardware, a paid
  tier, a platform. The conditions are kept on the journey (a book saved before opens
  with none). The agent may make one direct, safe change to meet one; if the feature is
  still not there after 12 moves it stops as "not available in this setup"
  (`precondition`), not "not in the app". A journey that changes a setting ends
  on a screen that shows its effect (research prompts `research-6`, explorer prompts
  `explore-14`).
- Research reads the maker's own lists of features first (store "what's new" notes, help,
  FAQ and support pages), never the app's code repository or its translation files;
  translation hosts are blocked like code hosts. Each journey has a guessed entry point,
  and the names research gives buttons and screens are hints the agent matches by
  meaning, not exact text.
- The phone part is a port and one adapter a platform: `device/port.py` is the interface,
  `device/conditions.py` names a walk's settings by what they mean, and everything that
  speaks Android lives in `device/android/` (adb, the screen tree, which code screens are
  in front, the settings commands). `device/ios/` is empty and says what a simulator
  adapter would bring. The adapter reads its own output: `showing` gives the explorer
  the names of the code screens in front, not Android's text, and the screen's
  fingerprint is in `screen.py`. Only `workspace.py` knows the workspace's folder layout,
  the dashboard's screenshot addresses included. Nothing a run does changes.
- Smaller files, same behaviour: the builder is a package of its own (`builder/`: the
  plan, the saved walks, the build, the results file, the scorecard's evidence), and a
  move's capture under other settings and how a walk ends are apart from the move
  (`explore/capture.py`, `explore/closing.py`). The modules share one parser for what
  their model saw (`module.parse_seen`), and the colour measures share their pixel
  arithmetic (`colors/pixels.py`). The Android adapter reads which classes scroll from
  the Android profile, so the screen types know no platform at all. A test fails when a
  file imports another file's private name, and every part says what it takes in, gives
  back and depends on.
- What differs from Android to iOS lives in one part, `platform`: a profile each, with
  how an app's own ids are written and read, the system's own and permission packages,
  dialog and sheet ids, which classes scroll and what kind of control each is, the touch
  target, and whether there is a system back button (iOS has none, and the agent is told
  so). Jetpack Compose's outer box is a rule of its toolkit there, not of the screen
  reader. The guard, the replay, the screen reader and colours take the profile they are
  handed, picked once from the app's platform. Nothing changes on Android.
- A control smaller than its platform advises is noted as tight against that platform's
  own number: 48 dp on Android, 44 points on iOS.
- Sizes are measured with the density the phone reports. The Android adapter reads it once
  a walk (`wm density`; an override wins) and every screen carries it and is saved with
  it (`units_per_pixel`, which a screen saved before loads without). A screen saved
  without it is measured as a typical phone of its platform, 412 dp across on Android and
  390 points on iOS, no longer 400 for both, and a size finding measured that way says it
  is a guess. A standard 48 dp Android button is no longer noted as tight: at 400 it
  measured 46.7.
- A dashboard that outlives its code says so. `journey serve` notes a fingerprint of
  journey's own files when it starts and, when they change on disk, every answer says the
  code is newer: the page asks for a restart and the terminal says it once. A failed check
  (a server error, no server, a saved file that cannot be read) is a line at the top with
  the server's own words, and the last picture that loaded stays, faded and marked with
  its age, so a failure never reads as "nothing is running". Saved source maps and
  journey lists with fields a newer journey added still load.
- The source count reads an app's own route type. On Android: a sealed class, interface
  or enum named by typed destinations (`composable<Route.Home>`), held on a back stack
  (`backStack: List<Route>`) or extending Navigation 3's `NavKey`, also in shared Kotlin
  Multiplatform code; a `when` that maps routes to what they draw is a set of
  destinations, and a route value handed on (`openRoute(Route.Detail(id))`,
  `backStack.add(Route.Item)`, `sheetRoute = Route.Map`) is a path. A function handed on
  (`::onAdd`) is followed like a call, and test source sets named `fooTest` are skipped.
  On iOS (SwiftUI): the start screen is what the phone app's `@main` App shows in its
  `WindowGroup` (another target's App, a test host or a UIKit app delegate keeps the old
  rule); an enum the code navigates with (`navigationDestination(for:)`, a stack of it,
  `.sheet(item:)` on an optional of it, `path.append`) maps each case to the view its
  `switch` or `if case` shows; what a sheet, cover or destination shows inside an `if let`
  or a `NavigationStack` is a screen; a path is a screen's code, with the helper views and
  once-declared functions it uses, making a screen or handing a route value on. Each
  SwiftUI screen keeps the words only it draws (`Text`, `Button`, `navigationTitle`,
  `NSLocalizedString`, `String(localized:)`, read through `Localizable.xcstrings` and
  `.strings`); iOS is not walked yet, so a SwiftUI screen without words of its own stays
  in scope. Notes say what is not read: route values outside every screen's code, route
  cases that show no view found. MBTA Go: Android 13 screens and 23 paths (9 and 13 in
  scope, was 6 paths and 1 in scope); iOS 15 screens and 29 paths, all but one screen in
  scope (was none). Wikipedia Android and OneBusAway Android count the same; Wikipedia
  iOS has 5 more paths, OneBusAway iOS 3 more screens and 3 more paths, Pocket Casts iOS
  9 more screens and 28 more paths.
- Every journey of a walk starts from the emulator snapshot when one is set: it is loaded
  again (light mode set again, then the app opened) before each journey and each look
  around, in the walk of the list, the second pass and a walk by ear. Before, it was
  loaded once a walk and the app only reopened between journeys, so a journey that
  changed the app's language, region or theme left it changed for the journeys after it.
  A step's `fresh_start` now means the app started from the snapshot (`reopened` says it
  was just opened); `run.json` counts the loads and their seconds, shown on the
  dashboard. Without a snapshot the run says settings may carry between journeys, and
  `journey run`, `explore` and `build` print a warning.
- Between journeys the app's data is now cleared by default instead of the snapshot being
  loaded again: on a real emulator, loading a snapshot several times in a row crashed its
  graphics. The snapshot is still loaded once at the start of a walk. A clear (`pm
  clear`, only ever for the app under test, checked by the guard) is followed by the
  runtime permissions the app held at the walk's start being granted again. The app then
  shows its first-launch screens: the model gets past them once, signed out and under
  the guard, and later journeys follow those moves as a recipe, asking the model only
  where a screen differs. Settings the first-launch screens set come back; others the
  snapshot had do not, and `run.json` says so (`restores` has the kind, count, seconds
  and that note; `onboarding` has the recipe's length and how often each made it).
  `--reset snapshot` (or `JOURNEY_RESET=snapshot`) loads the snapshot again as before.
  Without a snapshot each journey now starts from cleared data too, so `fresh_start` is
  true there, and the warning says set-up must be redone each journey.
- Telemetry, recorded locally by default and sent nowhere unless you set it up
  (`JOURNEY_TELEMETRY`: `off`, `local`, `1`, `2`). Each command keeps a `command` event
  (its name, flag names only, exit code, a duration bucket) in
  `<workspace>/telemetry/events.jsonl`; a walk adds a `run_summary` (counts only: moves,
  cost, time, stop reasons, lesson signal ids, source scope counts) and, with an answer
  key, a `score`. Every body is built from an allowlist; screen text, the model's
  thinking and screenshots are never recorded. At level 1 or 2 events are sent as
  OpenTelemetry (OTLP/HTTP JSON) to the endpoint you name in `JOURNEY_OTEL_ENDPOINT`, your
  own collector or a vendor's, and nowhere else. `journey usage` shows the totals,
  `journey share --preview` prints exactly what would be sent, and `journey doctor` shows
  the level and the endpoint's host ([docs/TELEMETRY.md](docs/TELEMETRY.md)).
  The command count is sent as a cumulative counter (a running total over the local
  record, from when it began) and a walk's moves, cost and time as gauges, which
  Grafana Cloud and other Prometheus-based backends accept. HTTPS certificates are always
  checked; when Python has no certificate authorities (python.org Python on macOS), the
  system's bundle is used. A failed send says which part went and which did not.
- `make bench` (`journey bench`): an offline benchmark of the built-in apps' saved source
  maps and the answer keys' numbers, written to `bench/results.json`.
- After a clear the app is put back as the walk found it, not only past its first-launch
  screens. The walk keeps the app's first screen once it was ready, and after each reset
  code compares the screen in front with it, coarsely: another screen, or a kind of item
  it had many of (map markers, list rows) down to less than half. A map that opened full
  and opens empty after a clear is a difference. The agent then gets a few moves to
  bring it back (signed out, under the guard; usually a "my location" or refresh
  control), and those moves are a recipe followed after the next resets. Where it cannot
  be done, the agent is not asked again, and `run.json` says how the app differed and
  which journeys started that way (`start_state`).
- The first-launch recipe is now followed alone after a clear (in one walk it never was,
  `by_recipe` 0 of 10). Two causes: a dialog drawn with no id at all (a Compose "What's
  New" box) had controls the replay could not name, so every move went back to the
  model; such a control is now named by its screen and its place, and found again only
  when it also says the same words. And a dialog that shows only some of the times is an
  optional step: when it does not show, its move is skipped and the recipe still counts
  as followed; when the model meets a new one, the old recipe's other moves are kept.
- A walk by ear reaches every item of a long screen. A screen is read in parts of 120
  items, as before, but the agent can now ask for the next part ("wait" with the text
  "more", or "from N") with nothing pressed on the phone; before, it was told to
  scroll, which moved the map and not the reading, so a stop's panel behind 290 map
  markers could not be reached.
- A journey that needs something there first (a starred item, a recent search) is told
  that the app was reset: it makes it true first with the fewest safe moves, or stops as
  `precondition` saying what was missing. A walk by ear that stops that way says so in
  its "not checked" line (explore prompts `explore-15`).
- `journey build` judges only what changed: a result is kept when its walk run, the light
  walk it was compared with and the module's `version` (new) are all as when it was
  judged. "Not checked" is always tried again, `--rewalk` judges again what it walks, and
  `--rejudge` judges everything again. The build says how many results it judged and
  how many it kept, and so does the dashboard while it judges. Results saved before
  modules had a version count as current on that point: they were judged the way modules
  judge today.
- A walk of any kind older than the journey's light walk (a walk under `walks/dark/` left
  over from before second passes, a walk by ear) is out of date for `journey build` too,
  not only old pictures: it is made again for those journeys only, so building again
  clears the "judged on an older walk" warning. Both go by one rule.
- After a fix, only the journeys it can touch are walked again: `journey affected APP` matches
  changed files (`--files`, or `--diff A..B` read with git) to the screens they define and
  to the walks that showed them, lists the files that define no known screen, and prints
  the `journey explore APP --journey ID ...` command; `--journey` walks only those journeys.
  `journey status` ends each line with the journey's id.
