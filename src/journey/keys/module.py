"""The keyboard check as a module (journey.module): `KEYS`.

It judges a walked journey: can every control the walk used take focus, and did any step
need a gesture a key cannot make? Given one screen's elements, it lists the controls on
it that cannot take focus. All of it is code; no model is used.
"""

from journey.keys.check import (
    BLOCKED,
    CAN,
    GESTURE,
    HARD,
    HELD,
    UNREACHABLE,
    Step,
    check,
    out_of_reach,
)
from journey.module import (
    BLOCKS,
    CHECK,
    FAILS,
    MINOR,
    PASSES,
    Finding,
    Module,
    Result,
    Shot,
    Tools,
    Walked,
    not_checked,
    unfinished,
)

NO_SCREENS = ("the walk did not save its screens, so nothing can be checked: walk the "
              "journey again")
VERDICT = {CAN: PASSES, HARD: CHECK, BLOCKED: FAILS}
SEVERITY = {UNREACHABLE: BLOCKS, GESTURE: MINOR, HELD: MINOR}


def _judge(tools: Tools, walked: Walked) -> Result:
    early = unfinished(walked)
    if early is not None:
        return early
    views = [Step(screen=s.screen, kind=s.kind, target=s.target, name=s.name,
                  direction=s.direction)
             for s in walked.steps if s.done and s.kind and s.screen is not None]
    if not views:
        return not_checked(NO_SCREENS)
    found = check(views)
    if found.verdict not in VERDICT:
        return not_checked(found.summary)
    findings = [Finding(r.outcome, SEVERITY[r.outcome], f"step {r.number} · {r.screen}", r.why)
                for r in found.steps if r.outcome in SEVERITY]
    judged = [r for r in found.steps if r.outcome != "skipped"]
    return Result(VERDICT[found.verdict], found.summary, tuple(findings),
                  {"steps": len(judged)})


def _judge_shot(tools: Tools, shot: Shot) -> Result:
    if shot.screen is None:
        return not_checked("a picture alone does not say which controls can take focus: "
                           "give the screen's elements too (--tree)")
    if not any(e.focusable for e in shot.screen.elements):
        return not_checked("this screen does not say which controls can take focus")
    names = out_of_reach(shot.screen)
    findings = [Finding(UNREACHABLE, BLOCKS, shot.name,
                        f"“{name}” does not say it can take focus, so a keyboard cannot "
                        "get to it") for name in names]
    return Result(FAILS if findings else PASSES,
                  f"{len(names)} controls on this screen do not say they can take focus"
                  if names else "every named control on this screen says it can take focus",
                  tuple(findings))


KEYS = Module(
    key="keys", label="Keyboard",
    about="Does every control it needs say it can take focus, with no gesture a key "
          "cannot make?",
    who="people who cannot use a touch screen", judge=_judge, judge_shot=_judge_shot,
    uses_model=False,
    # a swipe only a finger can make is a pointer gesture (2.5.1) and, like a long press
    # only a finger can make, something a keyboard cannot do (2.1.1): the two rules ask
    # for different ways round it, so a swipe counts on both
    rules={UNREACHABLE: ("2.1.1",), GESTURE: ("2.5.1", "2.1.1"), HELD: ("2.1.1",)},
    version="2")
