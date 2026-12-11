# A module, start to finish

Back to [Writing a module](WRITING_A_MODULE.md).

## ✍️ Write it

A complete module that flags screens with too many things to press:

```python
# src/a11y_lens/crowding/module.py
from a11y_lens.module import MINOR, Finding, Module, Result, Shot, Tools, Walked
from a11y_lens.module import not_checked, screens, verdict_of
from journey_core.screen import Observation

LIMIT = 12


def crowded(screen: Observation, where: str) -> list[Finding]:
    buttons = [e for e in screen.elements if e.clickable and e.area > 0]
    if len(buttons) <= LIMIT:
        return []
    return [Finding("crowded", MINOR, where, f"{len(buttons)} things to press on one screen")]


def judge(tools: Tools, walked: Walked) -> Result:
    findings = [f for _, step in screens(walked, pictures=False)
                if step.screen is not None for f in crowded(step.screen, step.name)]
    if not any(step.screen is not None for step in walked.steps):
        return not_checked("the walk did not save its screens: walk the journey again")
    return Result(verdict_of(findings), f"{len(findings)} crowded screens", tuple(findings))


def judge_shot(tools: Tools, shot: Shot) -> Result:
    if shot.screen is None:
        return not_checked("this needs the screen's elements (--tree)")
    findings = crowded(shot.screen, shot.name)
    return Result(verdict_of(findings), f"{len(findings)} crowded screens", tuple(findings))


CROWDING = Module(key="crowding", label="Crowded screens",
                  about="Are there too many things to press on one screen?",
                  who="people with motor or cognitive disabilities",
                  judge=judge, judge_shot=judge_shot, uses_model=False)
```

## 🔗 Plug it in

1. Export it: `crowding/__init__.py` holds `from a11y_lens.crowding.module import CROWDING`.
2. Add it to `ALL` in [`a11y_lens/modules.py`](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/modules.py).
3. Add it to `MODULES` and `ALLOWED` in the architecture tests, there and here.
4. Test it with the fakes in `journey_core/testing.py`.

Then `journey build APP --with crowding` runs it. For the scorecard, name its rules
(`rules={"crowded": ("2.5.8",)}`); a new rule goes in `CRITERIA` in `scorecard/card.py`. A
module that uses a model: see `a11y_lens/colors/review.py`.

## 🐍 Use a module from Python

No builder, no app, no workspace:

```python
from pathlib import Path
from a11y_lens.colors.module import COLOURS
from a11y_lens.module import Shot, Tools
from journey_core.llm import ClaudeCodeLLM

tools = Tools(ClaudeCodeLLM("claude-opus-5-5", "medium"))
result = COLOURS.judge_shot(tools, Shot(png=Path("shot.png").read_bytes()))
print(result.verdict, result.summary)
```

For a whole journey, build a `Walked` from your own data and call `judge`.

## ✂️ Lift it into its own project

Copy the package and `a11y_lens/module.py`, depend on mobile-journey-core, rename the
imports, and take its tests. Keep the Apache-2.0 `LICENSE`, the `NOTICE` and a citation file.
