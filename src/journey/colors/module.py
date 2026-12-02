"""The colour check as a module (journey.module): `COLOURS`.

It judges each kind of screen a walk showed, once: measured text contrast, and a model
looking at the screen as people with other colour vision see it. It can be given the
light walk, or a walk made with the phone in dark mode ("colours:dark"): the judging is
the same, the screens differ.
It also judges one screenshot from anywhere.
"""

from journey.colors.contrast import can_measure
from journey.colors.review import VERSION, ColourReview, review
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

STUCK = "colours_stuck"
NEEDS_PILLOW = ("colours measures contrast and makes the colour-vision views with Pillow, "
                "which is not installed: pip install 'mobile-journeys[fast]'")


def findings_of(found: ColourReview, where: str) -> list[Finding]:
    out = [Finding("contrast", SERIOUS, where, f"“{m.text}”: {m.ratio} to 1 "
                   f"({m.text_colour} on {m.background}), needs {m.needed}")
           for m in found.failed]
    out += [Finding("icon_contrast", SERIOUS, where, f"icon “{p.name}”: {p.ratio} to 1 "
                    f"({p.colour} against {p.background}), needs {p.needed}")
            for p in found.failed_parts if p.kind == "icon"]
    # a field's edge is needed only where nothing else shows it is a field: worth a look
    out += [Finding("field_contrast", MINOR, where, f"text field “{p.name}”: its edge is "
                    f"{p.ratio} to 1 ({p.colour} against {p.background}); people may not see "
                    f"where to type unless its hint or its place tells them (needs {p.needed} "
                    "where the edge is what shows it)")
            for p in found.failed_parts if p.kind == "field"]
    out += [Finding(s.kind, SERIOUS if s.severity == "serious" else MINOR, where,
                    f"{s.where}: {s.what}".strip(": ")
                    + (f" (affects: {', '.join(s.who)})" if s.who else ""))
            for s in found.seen]
    return out


def _judge(tools: Tools, walked: Walked) -> Result:
    early = unfinished(walked)
    if early is not None:
        return early
    if not can_measure():
        return not_checked(NEEDS_PILLOW)
    if walked.wrong_theme:
        # colours are the one thing a theme changes: the wrong theme's are not this walk's
        return not_checked(f"the app stayed in its {walked.wrong_theme} theme, though this "
                           f"walk is made for the {walked.theme} one: the app has a theme "
                           "setting of its own that could not be switched. Set it to follow "
                           "the phone, then walk again")
    findings: list[Finding] = []
    cost, reviewed, skipped, measured, parts = 0.0, 0, 0, 0, 0
    for key, step in screens(walked):
        memo = ("colours", walked.walk, key)     # a kind of screen is reviewed once a command
        if memo not in tools.memo and step.picture is not None:
            try:
                found = review(tools.model(), step.picture(),
                               step.screen.elements if step.screen else (), tools.platform,
                               step.screen.units_per_pixel if step.screen else None)
            except LLMError as err:
                if type(err) is not LLMError:
                    raise                        # a plan limit stops the whole command
                skipped += 1                     # one screen failed: go on with the rest
                continue
            cost += found.cost_usd
            tools.memo[memo] = found
        found = tools.memo[memo]
        reviewed += 1
        measured += len(found.measured)
        parts += len(found.parts)
        findings += findings_of(found, step.name)
    halted = stuck(walked, STUCK)
    if halted is not None:
        findings.append(halted)
    if not reviewed and halted is None:
        return not_checked("no screenshots to review"
                           + (f"; {skipped} could not be reviewed" if skipped else ""))
    failing = len({f.where for f in findings if f.severity == SERIOUS})
    summary = (f"{failing} of {reviewed} screens fail" if failing
               else f"{reviewed} screens reviewed, none fail")
    if halted is not None:
        summary += "; and the walk could not be finished this way"
    return Result(verdict_of(findings), summary
                  + (f"; {skipped} could not be reviewed" if skipped else "")
                  + cut_short(walked),
                  tuple(findings), {"screens": reviewed, "texts_measured": measured,
                                    "parts_measured": parts}, cost)


def _judge_shot(tools: Tools, shot: Shot) -> Result:
    if not can_measure():
        return not_checked(NEEDS_PILLOW)
    found = review(tools.model(), shot.png, shot.screen.elements if shot.screen else (),
                   tools.platform, shot.screen.units_per_pixel if shot.screen else None)
    findings = findings_of(found, shot.name)
    return Result(verdict_of(findings), found.summary, tuple(findings),
                  {"texts_measured": len(found.measured),
                   "parts_measured": len(found.parts), "views": list(found.views),
                   "notes": list(found.notes)}, found.cost_usd)


COLOURS = Module(
    key="colours", label="Colour and contrast",
    about="Measured contrast of text, icons and text fields, and each screen as people "
          "with other colour vision see it.",
    who="people with low vision or who see colour differently",
    judge=_judge, judge_shot=_judge_shot, walks=("light", "dark"),
    # faint text is 1.4.3, a faint icon, outline or state mark 1.4.11. Something that
    # vanishes once its colour is gone was set apart by colour alone: 1.4.1.
    # "low_contrast" is the one kind reviews made before colours-3 gave for both faint
    # text and faint parts; it stays under 1.4.11, where it always was, since which it
    # was is not saved and filing it under both rules would count it twice.
    rules={"contrast": ("1.4.3",), "text_over_picture": ("1.4.3",),
           "low_contrast_text": ("1.4.3",), "icon_contrast": ("1.4.11",),
           "field_contrast": ("1.4.11",), "low_contrast_part": ("1.4.11",),
           "colour_only": ("1.4.1",), "states_look_alike": ("1.4.1",),
           "vanishes": ("1.4.1",), "low_contrast": ("1.4.11",)},
    version=VERSION)
