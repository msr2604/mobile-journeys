# How it works

What journey does with an app, step by step. For how the code is built, see
[Architecture](ARCHITECTURE.md).

## 🧭 The three stages

The stages share one **journey list**. The dashboard, the terminal view and the report
all read that list as it changes.

```mermaid
flowchart LR
    web["Public pages<br/>store, help, release notes"] --> R["1 · Research<br/>what do people<br/>use the app for?"]
    R --> B[("The journey list")]
    phone["The app on an<br/>Android emulator<br/>or iOS simulator"] <--> E["3 · Explore<br/>the agent walks<br/>each journey"]
    B <--> E
    code["The app's<br/>source code"] --> S["2 · Source<br/>count screens<br/>and paths"]
    S --> C["Coverage"]
    E -. which screens showed .-> C
    B --> V["Dashboard · report"]
    C --> V
```

1. **Research** reads public pages and lists journeys, each with a goal, steps and sources.
2. **Source** counts screens and paths in the code. The agent never sees it ([Coverage](COVERAGE.md)).
3. **Explore** has an AI agent use the app on an emulator, by sight. It walks each journey,
   saves every screen, and fixes the list: it adds, corrects and removes journeys.

Both research and explore stop by one rule: **nothing new for two minutes.**

Between journeys the app's data is cleared, so each journey starts fresh.

## 👣 One move of the agent

Every action passes a **guard** written in code before it touches the phone. Every "done"
gets a **second look** at the screenshots. It is told what the agent did and what it called
each screen, but not its reasoning. It is the same kind of model, not a person.

```mermaid
sequenceDiagram
    participant X as Explorer
    participant P as Phone
    participant M as Model
    participant G as Guard (code)
    X->>P: read the screen
    X->>M: the journey, recent moves, the screen
    M-->>X: one action
    X->>G: may this happen?
    alt allowed
        X->>P: tap, type, scroll, back
    else refused (pay, sign in, publish...)
        G-->>X: no, and why
    end
    opt the agent says done
        X->>M: second look at the last screenshots
    end
```

## 🏁 How a journey ends

| End | Meaning |
|---|---|
| completed | the agent said done, and the second look agrees |
| said done, not confirmed | even after 3 more moves the screenshots do not show it |
| stopped at a safety limit | the next step would pay, sign in or publish |
| not in the app | the app does not offer it |
| not finished | out of moves, stuck, an app error, or a condition not met |
| needs sign-in | set aside before the walk: it needs an account |
| removed | the agent learned it is not real |

## ♿ Then the modules

`journey build` runs **modules** on the saved walks. Each asks one accessibility question.
Some need a second pass on the phone, such as dark mode. One opt-in module, `by-ear`, walks
again with no picture: only what a simulated screen reader says. See [Modules](MODULES.md).

Next: [What journey checks of itself](self-checks.md).
