# Example: Wikipedia for Android

What journey gave for a real app, without running anything yourself. The app is
[Wikipedia for Android](https://github.com/wikimedia/apps-android-wikipedia) (version
`50619-r-2026-11-18`), walked signed out on an Android emulator in November 2026 with
`claude-opus-5-5`. The numbers come from journey's own records of those walks. This page
is a snapshot of that build and will not be kept up to date. Words used here:
[Glossary](GLOSSARY.md).

These are machine findings from walks of one build, kept to show what journey's output
looks like. They are not an audit of Wikipedia and not a claim about its current version.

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
| 1.4.1 Use of Color | fails | 138 | 36 |
| 1.4.3 Contrast (Minimum) | fails | 37 | 31 |
| 1.4.4 Resize Text | fails | 169 | 42 |
| 1.4.11 Non-text Contrast | fails | 35 | 39 |
| 2.1.1 Keyboard | to look at | 1 | 4 |
| 2.2.1 Timing Adjustable | to look at | 8 | 5 |
| 2.2.2 Pause, Stop, Hide | no problem found | | |
| 2.4.6 Headings and Labels | fails | 109 | 41 |
| 2.5.1 Pointer Gestures | no problem found | | |
| 2.5.8 Target Size (Minimum) | no problem found | | |
| 3.3.3 Error Suggestion | no problem found | | |
| 4.1.2 Name, Role, Value | fails | 7 | 26 |

"Fails" means at least one finding breaks the rule; "to look at" means a person should
judge it; "no problem found" does not show the rule is met. A few of the findings:

- **1.4.3**: "Add Wikipedia languages" on the search screen is 4.32 to 1 (#72777d on
  #f9fafb); the rule asks for 4.5.
- **2.2.1**: "This change will apply the next time you open the app." was gone after about
  2 seconds, with nobody dismissing it.
- **4.1.2**: a button on an open article that a simulated screen reader reads only as
  "unlabeled, button".

Not redone: the by-ear pass and the French pass, which need the phone, keep their earlier
judging. Some of the second-pass captures come from an earlier walk than the latest one,
and the scorecard says so. Many WCAG rules need a person and are not on the card at all.

## Run it yourself

```bash
journey run wikipedia                    # research, source, walk, report
journey build wikipedia --with all       # the modules, including the second passes
journey scorecard wikipedia              # the findings against WCAG 2.2
journey serve                            # all of it, with every screenshot, on the dashboard
```

Setup first: [Getting started](GETTING_STARTED.md).
