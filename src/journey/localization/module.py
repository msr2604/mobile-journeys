"""The localization check as a module (journey.module): `LOCALIZATION`.

It judges the screens of a walk made with the app set to another language
("localization:fr", "localization:ar"): is everything translated, does it fit, are dates
and numbers written the right way? It is given the light walk of the same journey too, so
it can tell which texts did not change. It also judges one screenshot, told its language.
"""

from journey.llm import LLMError
from journey.localization.review import VERSION, LocalizationReview, review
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
from journey.screen import texts_of

NO_LANGUAGE = ("say which language the screen should be in: a tag like fr, ar or pt-BR "
               "(localization:fr, or --language fr for one screenshot)")
RAW = {"placeholder": "a placeholder is shown instead of its value"}


def findings_of(found: LocalizationReview, where: str) -> list[Finding]:
    out = [Finding(kind, SERIOUS, where, f"“{text}”: {RAW[kind]}") for kind, text in found.raw]
    out += [Finding(s.kind, SERIOUS if s.severity == "serious" else MINOR, where,
                    (f"“{s.words}” ({s.where}): " if s.words else f"{s.where}: ") + s.what)
            for s in found.seen]
    return out


def _judge(tools: Tools, walked: Walked) -> Result:
    language = walked.options.get("language", "")
    if not language:
        return not_checked(NO_LANGUAGE)
    early = unfinished(walked)
    if early is not None:
        return early
    reference = frozenset(text for step in (walked.reference.steps if walked.reference else ())
                          if step.screen is not None for text in texts_of(step.screen.elements))
    findings: list[Finding] = []
    cost, reviewed, skipped = 0.0, 0, 0
    for key, step in screens(walked):
        memo = ("localization", language, key)
        if memo not in tools.memo and step.picture is not None:
            try:
                found = review(tools.model(), step.picture(), language, step.screen, reference)
            except LLMError as err:
                if type(err) is not LLMError:
                    raise
                skipped += 1
                continue
            cost += found.cost_usd
            tools.memo[memo] = found
        reviewed += 1
        findings += findings_of(tools.memo[memo], step.name)
    halted = stuck(walked, "language_stuck")
    if halted is not None:
        findings.append(halted)
    if not reviewed and halted is None:
        return not_checked("no screenshots to review"
                           + (f"; {skipped} could not be reviewed" if skipped else ""))
    failing = len({f.where for f in findings if f.severity == SERIOUS})
    summary = (f"{failing} of {reviewed} screens have problems in {language}" if failing
               else f"{reviewed} screens reviewed in {language}, none fail")
    if halted is not None:
        summary += "; and the walk could not be finished this way"
    return Result(verdict_of(findings), summary
                  + (f"; {skipped} could not be reviewed" if skipped else "")
                  + ("" if reference else "; there was no light walk to compare with")
                  + cut_short(walked),
                  tuple(findings), {"language": language, "screens": reviewed}, cost)


def _judge_shot(tools: Tools, shot: Shot) -> Result:
    language = shot.options.get("language", "")
    if not language:
        return not_checked(NO_LANGUAGE)
    found = review(tools.model(), shot.png, language, shot.screen)
    findings = findings_of(found, shot.name)
    return Result(verdict_of(findings), found.summary, tuple(findings),
                  {"language": language}, found.cost_usd)


LOCALIZATION = Module(
    key="localization", label="Localization",
    about="Each screen with the app in another language: is it translated, and does it fit?",
    who="people who use the app in another language",
    judge=_judge, judge_shot=_judge_shot, walk="language=", walks=("language=",),
    reference=True, opt_in=True, version=VERSION)
