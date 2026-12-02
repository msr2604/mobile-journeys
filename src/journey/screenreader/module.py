"""The screen-reader checks as modules (journey.module): `READER` and `BY_EAR`.

READER judges a journey that was walked by sight: each step is replayed by ear. It also
judges one screenshot, given the screen's elements: what is read out and what is wrong.

BY_EAR brings its own walk: the agent walks the journey with no picture, only what a
screen reader says (`ByEar`). Its verdict is how that walk ended; the walk's own second
look, made from the screenshots, is what confirms it.

READER is the default: it needs no phone and costs one small call a step. BY_EAR is
opt-in: the agent finds its own way with every move decided by the model, so it costs a
full walk. It runs only when it is named.
"""

from journey.module import (
    BLOCKS,
    CHECK,
    FAILS,
    HINT,
    MINOR,
    PASSES,
    Finding,
    Module,
    Result,
    Shot,
    Tools,
    Walked,
    not_checked,
    stuck,
    unfinished,
)
from journey.screenreader.audit import audit
from journey.screenreader.view import ByEar
from journey.screenreader.walk import BLOCKED, CAN, HARD, VERSION, StepView, find, walk

NO_SCREENS = ("the walk did not save its screens, so nothing can be read out: walk the "
              "journey again")
VERDICT = {CAN: PASSES, HARD: CHECK, BLOCKED: FAILS}
SEVERITY = {"unlabeled": BLOCKS, "lost": BLOCKS, "misled": MINOR}
HINTS = ("tight_target",)        # smaller than the platforms advise, but within the rule


def _judge(tools: Tools, walked: Walked) -> Result:
    early = unfinished(walked)
    if early is not None:
        return early
    done = [s for s in walked.steps if s.done and s.kind and s.screen is not None]
    if not done:
        return not_checked(NO_SCREENS)
    views = []
    for i, s in enumerate(done):
        leads_to = done[i + 1].name if i + 1 < len(done) else (
            walked.done_when or walked.goal or "the end of this")
        if s.screen is None:
            continue
        views.append(StepView(screen=s.screen, kind=s.kind, target=s.target, name=s.name,
                              leads_to=leads_to))
    replay = walk(tools.model(), walked.name, walked.goal, views, tools.platform)
    if replay.verdict not in VERDICT:
        return not_checked(replay.summary)
    findings = [Finding(r.outcome, SEVERITY[r.outcome], f"step {r.number} · {r.screen}",
                        (f"needed “{r.wanted}”" if r.wanted else "the control that was used")
                        + (f", chose “{r.picked}”" if r.picked else "")
                        + (f": {r.why}" if r.why else ""))
                for r in replay.steps if r.outcome in SEVERITY]
    seen: set[tuple[str, str, int]] = set()
    for r in replay.steps:                       # what else is wrong on the screens on the way
        for f in r.findings:
            if (r.screen, f.kind, f.index) not in seen:
                seen.add((r.screen, f.kind, f.index))
                findings.append(Finding(f.kind, HINT if f.kind in HINTS else MINOR,
                                        r.screen, f.detail))
    verdict = VERDICT[replay.verdict]
    if verdict == PASSES and any(f.severity != HINT for f in findings):
        verdict = CHECK                          # it can be done, and there is something to fix
    judged = [r for r in replay.steps if r.outcome != "skipped"]
    return Result(verdict, replay.summary, tuple(findings),
                  {"steps": len(judged), "found": sum(r.outcome == "found" for r in judged)},
                  replay.cost_usd)


def _judge_shot(tools: Tools, shot: Shot) -> Result:
    if shot.screen is None:
        return not_checked("a picture alone does not say what a screen reader would read: "
                           "give the screen's elements too (--tree)")
    report = audit(shot.screen, platform=tools.platform)
    findings = [Finding(f.kind, BLOCKS if f.severity == "blocks" else
                        HINT if f.kind in HINTS else MINOR, shot.name, f.detail)
                for f in report.findings]
    summary = (f"the screen reader stops on {len(report.stops)} items; "
               f"{len(findings)} problems")
    cost = 0.0
    want = shot.options.get("want", "")
    if want:
        pick = find(tools.model(), shot.screen, want, platform=tools.platform)
        cost = pick.cost_usd
        if pick.index < 0:
            findings.append(Finding("lost", BLOCKS, shot.name,
                                    f"by ear, nothing leads to “{want}”"
                                    + (f": {pick.trouble}" if pick.trouble else "")))
        summary += f". By ear, to get to “{want}”: " + (f"“{pick.heard}”" if pick.heard
                                                       else "nothing fits")
    verdict = FAILS if any(f.severity == BLOCKS for f in findings) else (
        CHECK if any(f.severity != HINT for f in findings) else PASSES)
    return Result(verdict, summary, tuple(findings),
                  {"stops": [s.text for s in report.stops]}, cost)


def _judge_by_ear(tools: Tools, walked: Walked) -> Result:
    if not walked.finished:
        return not_checked("the walk by ear did not get to an end ("
                           + (walked.outcome or walked.stopped_by or "not walked")
                           + "): walk it again")
    moves = {"moves": len(walked.steps)}
    if walked.ended == "completed":
        return Result(PASSES, f"walked by ear in {len(walked.steps)} moves, and the second "
                              f"look confirmed it: {walked.outcome}"[:300], (), moves)
    if walked.ended == "unverified":
        return Result(CHECK, "the agent says it got there by ear, but the second look could "
                             f"not confirm it: {walked.outcome}"[:300], (), moves)
    halted = stuck(walked, "blind_stuck")
    if halted is None:                           # stopped, but not by having no picture
        if walked.stopped_by == "precondition":
            return not_checked("the journey needs something first that the walk could not "
                               "set up after the reset, so it was not tried by ear: "
                               + (walked.outcome or "no reason was given"))
        why = walked.stopped_by.replace("_", " ") or "there is no light walk to compare with"
        return not_checked(f"the walk by ear ended early ({why}): that says nothing about "
                           "doing it by ear")
    return Result(FAILS, f"by ear the walk got stuck: {walked.outcome}"[:300], (halted,), moves)


READER = Module(
    key="reader", label="Screen reader, replayed",
    about="Each step of the walk, judged by ear: only what a screen reader says.",
    who="blind people", judge=_judge, judge_shot=_judge_shot,
    rules={"unlabeled": ("1.1.1", "4.1.2"), "lost": ("4.1.2",), "misled": ("2.4.6",),
           "vague_label": ("2.4.6",), "same_label": ("2.4.6",), "small_target": ("2.5.8",),
           "order_jump": ("1.3.2", "2.4.3")}, version=VERSION)

BY_EAR = Module(
    key="by-ear", label="Walked by ear",
    about="The agent walks it again with no picture, only what a screen reader says.",
    who="blind people", judge=_judge_by_ear, walk="by-ear", walks=("by-ear",),
    uses_model=False, opt_in=True, view=ByEar(), rules={"blind_stuck": ("4.1.2",)})
