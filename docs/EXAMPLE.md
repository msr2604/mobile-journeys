# Example: six Android apps

Six open-source apps, walked signed out on an Android emulator in November and December
2026 with `claude-opus-5-5`. Each was installed from Google Play.

This is what an AI agent reported, not an audit. Nobody checked each "completed" by hand.
The walks ran over several weeks while the tool changed. This page will not be kept up to
date.

![An AI agent using the Wikipedia app on an Android emulator: it taps the search box, types "Moon", opens the article, finds the word "crater"](images/walk.gif)

## 📖 Wikipedia, in detail

[Wikipedia for Android](https://github.com/wikimedia/apps-android-wikipedia), version
`50619-r-2026-11-18`. The latest full walk: 56 journeys, 1,281 moves, 3 h 03 min, and
$53.60 at API prices (8 more need an account and were left out). Research and the modules came on top.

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

**Coverage.** The code has 113 screens and 244 paths a signed-out user can reach (six rules
for what needs an account were written by hand). Across 5 walks, journey saw 71 screens
(63%) and 90 paths (37%). See [Coverage](COVERAGE.md).

## ♿ Accessibility findings

There are none on this page for now. The ones shown here came from an older version of the
checks, and a review in December 2026 found that many of them blamed an app for what the
check got wrong. They come back when the walks are judged again and a person has checked a
sample.

## 📱 All six apps

| App | Built with | Completed / tried | Screens seen in its best walk |
|---|---|---|---|
| [Wikipedia](https://github.com/wikimedia/apps-android-wikipedia) | native | 42 / 56 | 66 of 113 (58%) |
| [Pocket Casts](https://github.com/Automattic/pocket-casts-android) | native | 56 / 85 | 5 of 126 (4%) |
| [OneBusAway](https://github.com/OneBusAway/onebusaway-android) | native | 37 / 57 | 13 of 18 (72%) |
| [MBTA Go](https://github.com/mbta/mobile_app) | native | 7 / 15 | 4 of 9 (44%) |
| [Joplin](https://github.com/laurent22/joplin) | React Native | 36 / 61 | 10 of 16 (62%) |
| [Open Food Facts](https://github.com/openfoodfacts/smooth-app) | Flutter | 21 / 33 | 17 of 58 (29%) |

- Screens are those in the source that a signed-out user can reach. A low number can mean
  that journey did not recognise a screen it was on: in Pocket Casts it names very few. So
  do not compare apps by it.
- Joplin was 24 of 61 at first. The guard was changed, and the 20 journeys that had not
  completed were walked again.
- Most journeys that did not complete were stopped by the guard or left the app.

## ▶️ Run it yourself

```bash
journey run wikipedia                    # research, source, walk, report
journey build wikipedia --with all       # the modules, with the second passes
journey scorecard wikipedia              # the findings against WCAG 2.2
journey serve                            # all of it on the dashboard
```

Set-up first: [Getting started](GETTING_STARTED.md).
