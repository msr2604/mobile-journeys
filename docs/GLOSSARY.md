# Glossary

The words journey uses, in one place.

| Word | Meaning |
|---|---|
| **journey** | something people do in the app, with a goal and steps: "save an article to read offline" |
| **journey list** (`book.json`) | every journey journey knows for one app, with its status and screenshots |
| **condition** | what a journey is only available under, as a source or the app says: a region or language, a kind of account, a feature flag or experimental setting, hardware, a paid tier, a platform. Kept on the journey as data; a walk that cannot meet one stops as `precondition` |
| **hint** | a button or screen name from research, not yet seen in the app: the agent matches it by meaning, not exact text |
| **walk** | the agent using the app to carry out one journey |
| **move** | one look at the screen and one action |
| **guard** | the code that decides whether an action may touch the phone |
| **second look** | the separate check of a journey the agent called done |
| **in scope** | reachable signed out, without paying, donating or publishing |
| **coverage** | in-scope screens reached and paths taken, out of all the code has |
| **run** | one exploration: its screenshots, moves, coverage and report |
| **snapshot** | a saved emulator state every walk starts from |
| **replay** | a walk made again following the saved walk's moves instead of asking the model for each one |
| **lesson** | a suggested change to journey itself, for a person to decide |
| **module** | one question about a walked journey, in a package of its own: `reader`, `colours`, `localization` |
| **pick** | a module and the walk it should judge: `colours`, `colours:dark`, `localization:fr` |
| **builder** | runs the modules you pick: finds or makes each walk, files each result |
| **light walk** | the walk: a journey walked by sight with the phone and the app in light mode |
| **capture** | a picture of the same screen another way (dark mode, largest text, another language), kept with nothing pressed |
| **second pass** | the saved route followed once more to make the captures every module asked for |
| **frame** | what makes two looks the same screen: the ids the app gave its own controls, not what a web page inside it shows |
| **motion** | what moved or vanished while a new screen was watched for a few seconds without a touch |
| **walk by ear** | a walk of its own, with no picture: the agent gets only what a screen reader says |
| **theme** | light or dark. Every walk names one; code sets the phone, measures what the app really shows, and the agent switches an app that keeps its own |
| **verdict** | what a module answers: no problem found, check, fails or not checked |
| **stop** | one item a screen reader reads out: its name, its kind, its state |
| **by ear** | judged only from what a screen reader says, without seeing the screen |
