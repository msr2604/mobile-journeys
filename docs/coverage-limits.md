# What the coverage numbers cannot tell you

Coverage has known gaps. Read it as a rough guide.

## ⚠️ Limits

| Limit | Effect |
|---|---|
| The reader works on code text, not a build | it over-counts (a reference that is not navigation) and under-counts (navigation built at run time). Paths are noisier than screens |
| Some screens are not reachable in practice | behind a server switch, a region or an experiment. They stay in the count, so real coverage is somewhat higher |
| Compose screens are seen by their words | a screen whose only own words show in one state (an empty list) is missed in another. The number is a floor |
| Flutter screens are seen by their words | run-time routes, dialogs and sheets are left out. The number is a floor |
| React Native screens are seen by their words | run-time route names, deep links and web views are left out. The number is a floor |
| iOS screens are seen by their words | a step counts only while the app is in front, and words with interpolation or split over lines are missed. The number is a floor |
| Coverage is not quality | reaching a screen says the agent got there, not that it took the way a person would |

## 📏 How close the word match is

Hand-checked walks, from the built-in apps:

| App | Toolkit | Screens named by their words | Wrong |
|---|---|---|---|
| OneBusAway | Compose | 38 of 52 screenshots (14 "not known") | 0 |
| Open Food Facts | Flutter | 110 screens | 2 |


Back to [Coverage](COVERAGE.md).
