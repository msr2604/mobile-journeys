# Writing a module

A module is one question about a walked journey. Modules live in
[mobile-a11y-lens](https://github.com/msr2604/mobile-a11y-lens); write a new one there.

## 📥 Input → 📤 Output

| | |
|---|---|
| **Takes** | a walked journey (`Walked`), or one screenshot (`Shot`), and `Tools` (a model, a scratch memo, the platform's profile) |
| **Gives** | a `Result`: a verdict, a summary, findings, facts, and what the model cost |
| **Needs** | `a11y_lens.module`, `journey_core.screen`, and `journey_core.llm` if it uses a model. Nothing else |

The contract is one file:
[`a11y_lens/module.py`](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/module.py).

## 🧩 A module is a `Module`

```python
Module(
    key="colours",                 # how it is picked
    label="Colour and contrast",   # for people
    about="...",                   # one line: what it finds out
    who="...",                     # who it helps
    judge=...,                     # (Tools, Walked) -> Result
    judge_shot=...,                # (Tools, Shot)   -> Result
    walk="light",                  # the walk it judges by default
    walks=("light", "dark"),       # every walk it can judge: colours:dark
    reference=False,               # also wants the light walk of the same journey
    uses_model=True,               # judging calls a model
    alone=False,                   # with no model, it still judges part of what it can
    opt_in=False,                  # runs only when named
    view=None, probe=None,         # equipment for a walk of its own
    rules={"contrast": ("1.4.3",)},  # WCAG 2.2 rules each kind of finding bears on
    version="colours-3",           # bump it whenever how it judges changes
)
```

Give `judge`, `judge_shot`, or both. The rest has defaults.

Any change to how a module judges must bump `version`, or old results are kept.

## 🧱 Three rules

Tests hold these (`tests/test_architecture.py`, here and in mobile-a11y-lens):

1. A module imports only the contract, the screen types, the platform profiles and the
   model interface. Never another module, the phone, the book or the explorer.
2. The builder and the dashboard import no module.
3. Only `a11y_lens/modules.py` knows every module.

## 📚 More

| Page | What it covers |
|---|---|
| [The contract in detail](module-contract.md) | every field of `Walked`, `Step`, `Shot`, `Tools` and `Result`, and the walks |
| [A module, start to finish](module-example.md) | a complete example, using it from Python, lifting it into its own project |
| [Modules and the builder](architecture-modules.md) | how the builder and the second pass work |
