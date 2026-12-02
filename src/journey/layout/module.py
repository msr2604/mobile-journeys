"""The large-text check as a module (journey.module): `LAYOUT`.

It judges the screens of a walk made with the phone's text at its largest: is anything
cut off, overlapping or out of reach? It also judges one screenshot taken that way.
"""

from journey.layout.review import VERSION, LayoutReview, review
from journey.llm import LLMError
from journey.module import (
    MINOR,
    SERIOUS,
    Finding,
    Module,
    Result,
    Shot,
    Tools,
    Walked,
    cut_short,
    not_checked,
    screens,
    stuck,
    unfinished,
    verdict_of,
)

KINDS = ("cut_off", "clipped", "overlap", "out_of_reach", "did_not_grow", "off_screen",
         "large_text_stuck", "pushed_off", "same_size")


def findings_of(found: LayoutReview, where: str) -> list[Finding]:
    out = [Finding(p.kind, SERIOUS, where, p.detail) for p in found.problems]
    out += [Finding(s.kind, SERIOUS if s.severity == "serious" else MINOR, where,
                    f"{s.where}: {s.what}".strip(": ")) for s in found.seen]
    return out


def pushed_off(walked: Walked) -> list[Finding]:
    """What code alone can say: a control the journey used that is no longer on the screen
    once the text is at its largest. It may only need scrolling to, so it is a place to
    look, not a failure; but nothing on the screen says it is there."""
    return [Finding("pushed_off", MINOR, step.name,
                    f"\"{step.missing}\", which this step uses, is not on the screen with the "
                    "largest text: it has to be scrolled to, if it can be reached at all")
            for step in walked.steps if step.missing]


def same_size(walked: Walked) -> list[Finding]:
    """What code alone can say: a screen where no text got bigger when the phone's text
    size was set to its largest. The app does not follow the person's setting there. The
    model cannot see this in one picture: with nothing bigger, nothing looks small."""
    seen: set[str] = set()
    out = []
    for step in walked.steps:
        if step.grew is False and step.name not in seen:
            seen.add(step.name)
            out.append(Finding("same_size", SERIOUS, step.name,
                               "no text on this screen is bigger with the phone's text "
                               "size at its largest: the app does not follow that setting "
                               "here"))
    return out


def _judge(tools: Tools, walked: Walked) -> Result:
    early = unfinished(walked)
    if early is not None:
        return early
    findings: list[Finding] = []
    cost, reviewed, skipped = 0.0, 0, 0
    for key, step in screens(walked):
        memo = ("layout", walked.walk, key)
        if memo not in tools.memo and step.picture is not None:
            try:
                found = review(tools.model(), step.picture(), step.screen)
            except LLMError as err:
                if type(err) is not LLMError:
                    raise
                skipped += 1
                continue
            cost += found.cost_usd
            tools.memo[memo] = found
        reviewed += 1
        findings += findings_of(tools.memo[memo], step.name)
    findings += pushed_off(walked) + same_size(walked)
    halted = stuck(walked, "large_text_stuck")
    if halted is not None:
        findings.append(halted)
    if not reviewed and halted is None:
        return not_checked("no screenshots to review"
                           + (f"; {skipped} could not be reviewed" if skipped else ""))
    failing = len({f.where for f in findings if f.severity == SERIOUS})
    summary = (f"{failing} of {reviewed} screens fail with the largest text" if failing
               else f"{reviewed} screens reviewed with the largest text, none fail")
    if halted is not None:
        summary += "; and the walk could not be finished this way"
    return Result(verdict_of(findings), summary
                  + (f"; {skipped} could not be reviewed" if skipped else "")
                  + cut_short(walked),
                  tuple(findings), {"screens": reviewed}, cost)


def _judge_shot(tools: Tools, shot: Shot) -> Result:
    found = review(tools.model(), shot.png, shot.screen)
    findings = findings_of(found, shot.name)
    return Result(verdict_of(findings), found.summary, tuple(findings), {}, found.cost_usd)


LAYOUT = Module(
    key="layout", label="Largest text",
    about="Each screen with text at 200%: is anything cut off, overlapping or out of reach?",
    who="people with low vision", judge=_judge, judge_shot=_judge_shot,
    walk="large-text", walks=("large-text",),
    rules=dict.fromkeys(KINDS, ("1.4.4",)), version=VERSION)
