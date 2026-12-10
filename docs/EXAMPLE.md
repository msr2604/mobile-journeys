# Example: six Android apps, with Wikipedia in detail

What journey gave for real apps, without running anything yourself. Six open-source
Android apps were walked signed out on an Android emulator in November and December 2026
with `claude-opus-5-5`, each installed from Google Play. Sections 1 to 3 follow one of
them, [Wikipedia for Android](https://github.com/wikimedia/apps-android-wikipedia)
(version `50619-r-2026-11-18`), step by step; [section 4](#4-all-six-apps) puts the six
side by side. The numbers come from journey's own records of those walks. This page is a
snapshot of those builds and will not be kept up to date. Words used here:
[Glossary](GLOSSARY.md).

These are machine findings from walks of one build of each app, kept to show what
journey's output looks like. They are not an audit of any app and not a claim about its
current version.

## What it took

The latest full walk (run `20261130T091405Z`): 64 journeys, 1,281 moves, 3 h 03 min, and
$53.60 of model calls at API prices. That is the walk alone: research, the second pass
for the modules and the modules' own judging come on top, and were not all recorded.

## 1. The journeys

Research read public information about the app and listed 51 journeys; the walk found 13
more in the app itself. Of the 137 quotes research cited, code found 14 on their page: the
walk, not the sources, is what shows a journey is real. Of the 64:

| How it ended | Journeys |
|---|---|
| completed | 42 |
| not finished (another app took over, the phone lacks something, a condition does not hold) | 9 |
| stopped at a safety limit (would publish, costs money, the guard refused) | 5 |
| out of scope (needs an account) | 8 |

A few of them, with how each ended:

| Journey | Result |
|---|---|
| Search for an article and read it | completed, 10 screenshots |
| Organise saved articles into reading lists | completed, 10 screenshots |
| Explore nearby places on the map | completed, 9 screenshots |
| Edit an article | stopped at a safety limit: the next step was Publish |
| Donate to Wikipedia | stopped at a safety limit: it starts a payment |
| Share an article or reading list | not finished: the system share sheet took over |
| Log in or create a Wikipedia account | out of scope: journey never signs in |

## 2. Coverage

The source stage counted 113 screens and 244 paths between them that a signed-out user
can reach (31 more screens need sign-in; 4 are behind a safety limit). Across 5 walks of
the app (November 28 to 30, 2,253 moves in all), journey saw 71 of the 113 screens (63%)
and 90 of the 244 paths (37%). The latest walk alone saw 66 screens (58%) and 77 paths
(32%). How these are counted, and what they leave out: [Coverage](COVERAGE.md).

## 3. The accessibility scorecard

The saved walks judged again with the current modules (December 2026) and laid against
WCAG 2.2 by `journey scorecard wikipedia`. Findings are counted once each, however many
screens show them; "journeys" is how many journeys they turned up in.

| WCAG 2.2 | Result | Findings | Journeys |
|---|---|---|---|
| 1.1.1 Non-text Content | to look at | 1 | 20 |
| 1.3.2 Meaningful Sequence | to look at | 18 | 36 |
| 1.4.1 Use of Color | fails | 12 fail, 61 to look at | 31 |
| 1.4.3 Contrast (Minimum) | fails | 9 fail, 15 to look at | 30 |
| 1.4.4 Resize Text | fails | 10 fail, 31 to look at | 41 |
| 1.4.11 Non-text Contrast | fails | 4 fail, 20 to look at | 33 |
| 2.1.1 Keyboard | to look at | 1 | 4 |
| 2.2.1 Timing Adjustable | to look at | 5 | 4 |
| 2.2.2 Pause, Stop, Hide | not checked (motion: 41 of 42 journeys) | | |
| 2.4.6 Headings and Labels | fails | 1 fail, 108 to look at | 41 |
| 2.5.1 Pointer Gestures | no problem found | | |
| 2.5.8 Target Size (Minimum) | no problem found | | |
| 3.3.3 Error Suggestion | no problem found | | |
| 4.1.2 Name, Role, Value | fails | 3 fail, 4 to look at | 26 |

"Fails" means at least one finding breaks the rule (the count says how many do); "to look at" means a person should
judge it; "no problem found" does not show the rule is met. "Not checked" means no module
that covers the rule judged every completed journey: here the motion pass did not reach
one of the 42. A few of the findings:

- **1.4.3**: "Add Wikipedia languages" on the search screen is 4.32 to 1 (#72777d on
  #f9fafb); the rule asks for 4.5.
- **2.2.1**: in Places, a "0.0" label on the search results for "Paris" was gone after
  about 1 second, with nobody dismissing it.
- **4.1.2**: a button on an open article that a simulated screen reader reads only as
  "unlabeled, button".

The second passes (by ear, French, dark colours, largest text, motion) were run again on
the phone in December 2026 on the then-current Play build, `50621-r-2026-11-30`, replaying
the saved walks. So this card mixes two builds: the light-walk results (keys, reader,
words, colours) are on `50619-r-2026-11-18`, and the second-pass results on
`50621-r-2026-11-30` (173 and 205 results). `journey scorecard` says so when it prints
the card. Many WCAG rules need a person and are not on the card at all.

## 4. All six apps

The same steps for each app: research, source counting, one walk, the second passes (by
ear, French, dark colours, largest text, motion) and the modules' judging. "In scope"
leaves out journeys that need an account; "rules" counts the 14 WCAG 2.2 rules on the
scorecard.

| App | Built with | Version | Screens in source | Completed / in scope | Rules that fail | To look at | No problem found | Not checked |
|---|---|---|---|---|---|---|---|---|
| [Wikipedia](https://github.com/wikimedia/apps-android-wikipedia) | native | 50619-r-2026-11-18 | 113 | 42 / 56 | 6 | 4 | 3 | 1 |
| [Pocket Casts](https://github.com/Automattic/pocket-casts-android) | native | 8.26 | 126 | 56 / 85 | 7 | 3 | 3 | 1 |
| [OneBusAway](https://github.com/OneBusAway/onebusaway-android) | native | 26.4.2 | 18 | 37 / 57 | 4 | 4 | 5 | 1 |
| [MBTA Go](https://github.com/mbta/mobile_app) | native | 2.2.2 | 9 | 7 / 15 | 5 | 4 | 5 | 0 |
| [Joplin](https://github.com/laurent22/joplin) | React Native | 3.7.14 | 16 | 36 / 61 | 6 | 3 | 5 | 0 |
| [Open Food Facts](https://github.com/openfoodfacts/smooth-app) | Flutter | 4.24.0 | 58 | 21 / 33 | 7 | 2 | 5 | 0 |

A rule is "not checked" when the one module that covers it missed a journey: motion on
1 of Wikipedia's 42 (2.2.2), the screen reader check on 1 of Pocket Casts' 56 (2.5.8) and
on 1 of OneBusAway's 37 (1.1.1).

What did not complete is mostly one of three things: the safety guard stopped a step
that would send, publish, pay, install or delete (MBTA Go's "Call MBTA customer support",
Joplin's "Record an audio note"); the journey left the app (a share sheet, the dialer, a
browser); or the app lacks what research expected (MBTA Go has no language setting).

In every app at least four rules had findings against them. Text contrast (1.4.3) failed in all six, and text
that does not grow (1.4.4) in five. No app had a finding against pointer gestures (2.5.1).
Each walk is one build on one emulator: a different phone, region or build can differ.

## Run it yourself

```bash
journey run wikipedia                    # research, source, walk, report
journey build wikipedia --with all       # the modules, including the second passes
journey scorecard wikipedia              # the findings against WCAG 2.2
journey serve                            # all of it, with every screenshot, on the dashboard
```

Setup first: [Getting started](GETTING_STARTED.md).
