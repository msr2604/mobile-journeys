# Glossary

The words journey uses, in one place.

| Word | Meaning |
|---|---|
| **journey** | something people do in the app, with a goal and steps: "save an article to read offline" |
| **journey list** (`book.json`) | every journey journey knows for one app, with its status and screenshots |
| **walk** | the agent using the app to carry out one journey |
| **move** | one look at the screen and one action |
| **guard** | the code that decides whether an action may touch the phone |
| **second look** | the separate check of a journey the agent called done |
| **in scope** | reachable signed out, without paying, donating or publishing |
| **coverage** | in-scope screens reached and paths taken, out of all the code has |
| **run** | one exploration: its screenshots, moves, coverage and report |
| **snapshot** | a saved emulator state every walk starts from |
| **replay** | a later walk following the light walk's moves instead of asking the model for each one |
| **lesson** | a suggested change to journey itself, for a person to decide |
| **module** | one question about a walked journey, in a package of its own: `reader`, `colours`, `localization` |
| **pick** | a module and the walk it should judge: `colours`, `colours:dark`, `localization:fr` |
| **builder** | runs the modules you pick: finds or makes each walk, files each result |
| **light walk** | a journey walked by sight with the phone and the app in light mode; other walks change one thing |
| **dark walk** | the same route in dark mode |
| **large-text walk** | the same route with the phone's text at its largest |
| **motion walk** | the same route, each new screen first watched for a few seconds without a touch, to see what moves or vanishes by itself |
| **walk by ear** | walked with no picture: the agent gets only what a screen reader says |
| **theme** | light or dark. Every walk names one; code sets the phone, measures what the app really shows, and the agent switches an app that keeps its own |
| **verdict** | what a module answers: passes, check, fails or not checked |
| **stop** | one item a screen reader reads out: its name, its kind, its state |
| **by ear** | judged only from what a screen reader says, without seeing the screen |
