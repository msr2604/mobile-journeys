"""The motion check as a module (journey.module): `MOTION`.

It brings a probe for a walk of its own: each new kind of screen is watched for a few
seconds without being touched. Its verdict comes from what those watches found. Given
the plain walk instead ("motion:plain"), it can only say where the screen was still
changing when the walk's own wait ran out: a place to look, not evidence.

A single screenshot says nothing about movement, so this module judges walks only.
"""

from collections.abc import Callable
from typing import Any

from journey.module import (
    MINOR,
    PLAIN,
    SERIOUS,
    Finding,
    Module,
    Result,
    Tools,
    Walked,
    not_checked,
    screens,
    unfinished,
    verdict_of,
)
from journey.motion.watch import from_wait, watch
from journey.screen import Observation

KEY = "motion"
MAY_MOVE = "may_move"            # the walk's own wait ran out: a hint, no rule is counted
SETTLE_WAIT = 3.0


def probe(look: Callable[[], Observation], obs: Observation) -> dict[str, Any]:
    """Watch the screen for a few seconds without touching it. A probe only looks: it is
    handed a way to look, never the phone."""
    return {KEY: watch(look).to_dict()}


def _judge(tools: Tools, walked: Walked) -> Result:
    early = unfinished(walked)
    if early is not None:
        return early
    findings: list[Finding] = []
    watched = 0
    for _, step in screens(walked, pictures=False):
        found = step.probed.get(KEY)
        if found is None:
            continue
        watched += 1
        findings += [Finding(f["kind"], SERIOUS, step.name, f["detail"])
                     for f in found.get("findings", [])]
    if watched:
        return Result(verdict_of(findings),
                      (f"{len(findings)} findings; " if findings
                       else "nothing moved by itself; ")
                      + f"{watched} screens were watched for movement",
                      tuple(findings), {"watched": watched})
    if all(s.settled is None for s in walked.steps):
        return not_checked("this walk did not record whether its screens came to rest: "
                           "walk the journey again")
    # Without a watch there is only "it was still changing when the wait ran out", which a
    # slow page does too. That is a reason to look, not a finding against a rule.
    seen: set[str] = set()
    for step in walked.steps:
        if step.settled is False and step.name not in seen:
            seen.add(step.name)
            findings += [Finding(MAY_MOVE, MINOR, step.name, f.detail)
                         for f in from_wait(False, SETTLE_WAIT)]
    how = "" if walked.walk != PLAIN else " (use the motion walk, not motion:plain)"
    return Result(verdict_of(findings),
                  (f"{len(findings)} screens were still changing after {SETTLE_WAIT:.0f} "
                   f"seconds; the motion walk times them{how}" if findings
                   else f"nothing was still changing when the walk looked; the motion walk "
                        f"times each screen{how}"),
                  tuple(findings), {"watched": 0})


MOTION = Module(
    key=KEY, label="Motion and time",
    about="Does a screen move by itself, or show messages that vanish?",
    who="people who read slowly, use a magnifier or are distracted by movement",
    judge=_judge, walk="motion", walks=("motion", "plain"), uses_model=False, probe=probe,
    rules={"moves": ("2.2.2",), "vanishing_message": ("2.2.1", "4.1.3")})
