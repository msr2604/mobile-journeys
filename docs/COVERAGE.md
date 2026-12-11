# Coverage

How much of the app the walks reached, as two numbers:

- **screens covered** = in-scope screens reached ÷ in-scope screens in the code
- **paths covered** = in-scope paths taken ÷ in-scope paths in the code

```mermaid
flowchart LR
    code["App source code"] --> G["screen-graph<br/>screens and paths"]
    G --> S["in scope?<br/>signed out, no paying"]
    phone["The phone during the walk"] --> Ref["referee<br/>which screen is showing"]
    S --> C["coverage %"]
    Ref --> C
```

Real numbers, from `journey status wikipedia`:

```
  source: 113 screens and 244 paths in scope (31 screens need sign-in, 4 are behind a safety limit)
  covered across 5 walks: 71/113 screens (63%), 90/244 paths (37%)
```

## 🚫 No source, no number

Coverage needs the app's code to count against. With no repository, journey says
**"Coverage: unavailable"** on the dashboard and in `journey status`. It never shows 0%.
Everything else works the same.

## 🎯 What is in scope

Screens behind an account, or behind a step the guard refuses, are out. Each rule writes
its reason in `source.json`:

1. **Names.** `LoginActivity` is *sign-in*; a debug screen is *internal*; `CheckoutView`
   or `DonateDialog` is *behind a safety limit*.
2. **Signed-in checks.** A path under a plain "signed in?" check in the code is out.
3. **Links.** A screen with no in-scope way in from the start screen is *unlinked*.
4. **Seen on the phone.** A screen that cannot be told apart on the phone is *unseen*, and left out.

## 👁️ How "reached" is measured

A **referee** reads which screen is showing at each step, from the phone itself. The agent
never sees the referee or the source map, so the measure cannot change the walk.

- Android names the showing activity and fragments. A screen it names is **reached**.
- A Compose, Flutter or React Native screen is not named. It is **seen by its own words**:
  words in its code that no other screen uses. No match means "not known". Nothing is guessed.
- A path A → B is **covered** when B came on screen right after an action on A.

## ➕ All walks together

Coverage counts every run of the journey list on the newest app version. A short re-walk
adds and takes nothing away. Each run's `coverage.json` holds that run alone.

More: [What is counted as a screen](coverage-sources.md) ·
[What the numbers cannot tell you](coverage-limits.md).
