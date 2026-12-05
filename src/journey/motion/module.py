"""The motion check as a module (journey.module): `MOTION`.

It brings a probe for a walk of its own: each new kind of screen is watched for a few
seconds without being touched. Its verdict comes from what those watches found, and from
nothing else: a walk that watched no screen is "not checked". Every step that was watched
counts, also a second look at a kind of screen seen before: a message that came and went
is of that moment. The same finding is filed once a journey.

A single screenshot says nothing about movement, so this module judges walks only.
"""

from collections.abc import Callable
from typing import Any

from journey.module import (
    MINOR,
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
from journey.motion.watch import watch
from journey.screen import Observation

KEY = "motion"


def probe(look: Callable[[], Observation], obs: Observation) -> dict[str, Any]:
    """Watch the screen for a few seconds without touching it. A probe only looks: it is
    handed a way to look, never the phone."""
    return {KEY: watch(look).to_dict()}


def _judge(tools: Tools, walked: Walked) -> Result:
    early = unfinished(walked)
    if early is not None:
        return early
    watched = sum(1 for _, step in screens(walked, pictures=False) if KEY in step.probed)
    seen: dict[tuple[str, str], Finding] = {}
    for step in walked.steps:
        # content that will not stop moving is the serious one; a message that went away
        # by itself is worth a look (was it there long enough?)
        for f in (step.probed.get(KEY) or {}).get("findings", []):
            seen.setdefault((f["kind"], f["detail"]), Finding(
                f["kind"], SERIOUS if f["kind"] == "moves" else MINOR, step.name, f["detail"]))
    findings = list(seen.values())
    if watched:
        return Result(verdict_of(findings),
                      (f"{len(findings)} findings; " if findings
                       else "nothing moved by itself; ")
                      + f"{watched} screens were watched for movement",
                      tuple(findings), {"watched": watched})
    return not_checked("no screen of this walk was watched for movement: this module judges "
                       "its own walk (`motion`), where each new screen is watched")


MOTION = Module(
    key=KEY, label="Motion and time",
    about="Does a screen move by itself, or show messages that vanish?",
    who="people who read slowly, use a magnifier or are distracted by movement",
    judge=_judge, walk="motion", walks=("motion",), uses_model=False, probe=probe,
    # a message that goes away by itself is about time (2.2.1). Whether a screen reader
    # is told of it (4.1.3) is another question, which watching the screen cannot answer.
    rules={"moves": ("2.2.2",), "vanishing_message": ("2.2.1",)}, version="2")
