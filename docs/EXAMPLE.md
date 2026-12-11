# Example: six Android apps

Six open-source apps, walked signed out on an Android emulator in November and December
2026 with `claude-opus-5-5`. Each was installed from Google Play.

These are machine findings from one build of each app, not an audit. This page will not
be kept up to date.

![An AI agent using the Wikipedia app on an Android emulator: it taps the search box, types "Moon", opens the article, finds the word "crater"](images/walk.gif)

## 📖 Wikipedia, in detail

[Wikipedia for Android](https://github.com/wikimedia/apps-android-wikipedia), version
`50619-r-2026-11-18`. The latest full walk: 64 journeys, 1,281 moves, 3 h 03 min, and
$53.60 at API prices. Research and the modules came on top.

Research listed 51 journeys. The walk found 13 more in the app.

```mermaid
pie title How the 64 Wikipedia journeys ended
    "completed" : 42
    "not finished" : 9
    "stopped at a safety limit" : 5
    "out of scope (needs an account)" : 8
```

| Journey | Result |
|---|---|
| Search for an article and read it | completed, 10 screenshots |
| Edit an article | stopped at a safety limit: the next step was Publish |
| Donate to Wikipedia | stopped at a safety limit: it starts a payment |
| Share an article or reading list | not finished: the system share sheet took over |

**Coverage.** The code has 113 screens and 244 paths a signed-out user can reach. Across
5 walks, journey saw 71 screens (63%) and 90 paths (37%). See [Coverage](COVERAGE.md).

## ♿ The Wikipedia scorecard

From `journey scorecard wikipedia`, the walks judged again in December 2026:

| Result | WCAG 2.2 rules |
|---|---|
| fails | 1.4.1 Use of Color, 1.4.3 Contrast, 1.4.4 Resize Text, 1.4.11 Non-text Contrast, 2.4.6 Headings and Labels, 4.1.2 Name, Role, Value |
| to look at | 1.1.1, 1.3.2, 2.1.1, 2.2.1 |
| no problem found | 2.5.1, 2.5.8, 3.3.3 |
| not checked | 2.2.2 (motion reached 41 of 42 journeys) |

One finding: "Add Wikipedia languages" has contrast 4.32 to 1 (#72777d on #f9fafb). The
rule asks for 4.5. "No problem found" does not show a rule is met.

## 📱 All six apps

| App | Built with | Screens in source | Completed / in scope | Rules that fail |
|---|---|---|---|---|
| [Wikipedia](https://github.com/wikimedia/apps-android-wikipedia) | native | 113 | 42 / 56 | 6 |
| [Pocket Casts](https://github.com/Automattic/pocket-casts-android) | native | 126 | 56 / 85 | 7 |
| [OneBusAway](https://github.com/OneBusAway/onebusaway-android) | native | 18 | 37 / 57 | 4 |
| [MBTA Go](https://github.com/mbta/mobile_app) | native | 9 | 7 / 15 | 5 |
| [Joplin](https://github.com/laurent22/joplin) | React Native | 16 | 36 / 61 | 6 |
| [Open Food Facts](https://github.com/openfoodfacts/smooth-app) | Flutter | 58 | 21 / 33 | 7 |

Most journeys that did not complete were stopped by the guard or left the app. Text contrast (1.4.3) failed in all six apps.

## ▶️ Run it yourself

```bash
journey run wikipedia                    # research, source, walk, report
journey build wikipedia --with all       # the modules, with the second passes
journey scorecard wikipedia              # the findings against WCAG 2.2
journey serve                            # all of it on the dashboard
```

Set-up first: [Getting started](GETTING_STARTED.md).
