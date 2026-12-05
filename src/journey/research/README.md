# research

Stage 1: what do people use this app for? Journeys are found from public information
only, never from the app's source and never from the app itself.

| Item | What |
|---|---|
| **Takes in** | an app's name and its public pages: store listing, help pages, release notes, reviews |
| **Gives back** | a ranked list of journeys, each with a goal, a guessed entry point, steps, the conditions it depends on and the quotes that back it |
| **Uses a model** | yes, with web search and fetch and nothing else |
| **Depends on** | the journey list (`book`), the model interface, `stopping.py` |

## Use it alone

```bash
journey research wikipedia      # needs no phone
journey status wikipedia        # the list it wrote
```

## How it works

```mermaid
flowchart LR
    L["Lenses<br/>(new user, daily use,<br/>settings, edge cases...)"] --> S["Searches,<br/>several at once"]
    S --> J["Journeys with<br/>quoted sources"]
    J --> C["Code opens each page<br/>and looks for the quote"]
    C --> B[("The journey list")]
    B -- "nothing new for 2 minutes" --> Stop["stop"]
```

- **Quotes are checked.** A journey cites pages with the exact words that support it; code
  fetches each page and looks for those words.
- **A quote not found is put right while research runs.** After each round, one extra
  call (no web) shows the model up to 12 such quotes, each once, with the page's own text
  closest to it (at most 600 characters). The model copies the right words or drops the
  citation. Code looks the new words up on the page again and keeps them only if they are
  there; a quote the model leaves or cannot fix stays marked "not found". The reply is
  kept as `round-NN-repair.json`.
- **The maker's own pages come first.** One first-round lens reads the app's store listing
  and its "what's new" notes, its help centre, FAQ and support pages: they list features
  most completely. Never its code repository or its translation files.
- **Names are hints.** The buttons and screens a journey names are research's guesses
  until a walk sees them; the explorer is told to match them by meaning, not exact text.
- **Conditions are written down.** When a source says a journey is only available under
  something (a region or language, a kind of account, a feature flag or experimental
  setting, hardware, a paid tier, a platform), it is kept on the journey as a condition,
  so the walk can tell "not in this setup" from "not in the app". None is guessed.
- **Completeness is estimated.** Every search that finds a journey is recorded, which
  gives "found N of about M" and not only "we stopped finding more".
- **Research stays off the app's source**, so it stays independent of the code: pages on
  source-code hosts and their copies, translation hosts (the app's strings), app-binary
  sites and the app's own repository hosts are refused to the model's page fetches and left out of its web search results, and the quote check
  never opens one (it is marked "blocked"). On the Claude plan a hook of journey's own adds
  them to every search's blocked sites, and a search whose hook cannot run is refused.

## Inside

`researcher.py` the loop · `lenses.py` the angles it searches from · `prompts.py` what
the model is told · `sources.py` checking quotes · `estimate.py` how many there are in all
