"""The plain-words check as a module (journey.module): `WORDS`.

It judges the words on the screens of a walked journey, or on one screen: are the app's
own words plain enough to follow? It reads text, so it needs the screen's elements.
"""

from journey.module import (
    MINOR,
    SERIOUS,
    Finding,
    Module,
    Result,
    Shot,
    Tools,
    Walked,
    not_checked,
    screens,
    unfinished,
    verdict_of,
)
from journey.screen import texts_of
from journey.words.review import VERSION, WordsReview, review

NO_SCREENS = ("the walk did not save its screens, so there are no words to read: walk the "
              "journey again")
NO_WORDS = ("these screens give no words to read (the app draws its text as a picture, or "
            "does not say it to the system), so nothing was judged")


def _result(found: WordsReview, facts: dict[str, object]) -> Result:
    findings = [Finding(s.kind, SERIOUS if s.severity == "serious" else MINOR, s.screen,
                        f"“{s.words}”: {s.why}" + (f" Plainer: “{s.plainer}”"
                                                   if s.plainer else ""))
                for s in found.seen]
    return Result(verdict_of(findings), found.summary, tuple(findings), facts,
                  found.cost_usd)


def _judge(tools: Tools, walked: Walked) -> Result:
    early = unfinished(walked)
    if early is not None:
        return early
    shown = [(step.name, texts_of(step.screen.elements))
             for _, step in screens(walked, pictures=False) if step.screen is not None]
    if not shown:
        return not_checked(NO_SCREENS)
    if not any(texts for _, texts in shown):
        return not_checked(NO_WORDS)
    return _result(review(tools.model(), shown), {"screens": len(shown)})


def _judge_shot(tools: Tools, shot: Shot) -> Result:
    if shot.screen is None:
        return not_checked("this check reads the screen's words from its elements: give "
                           "them too (--tree)")
    texts = texts_of(shot.screen.elements)
    if not texts:
        return not_checked(NO_WORDS)
    return _result(review(tools.model(), [(shot.name, texts)]), {})


WORDS = Module(
    key="words", label="Plain words",
    about="Are the app's own words plain enough to follow?",
    who="people with cognitive or learning disabilities, and second-language readers",
    judge=_judge, judge_shot=_judge_shot,
    # jargon, abbreviations and long sentences are findings too, but bear on no A or AA
    # rule (only on 3.1.5 Reading Level, which is AAA), so they are kept off the scorecard
    # an error that does not say what went wrong or what to do next always leaves the
    # person without a way to put it right (3.3.3); only some also fail to say what went
    # wrong (3.3.1), and which it was is not saved, so it is not counted there
    rules={"two_names": ("3.2.4",), "unclear_error": ("3.3.3",),
           "unclear_action": ("2.4.6",)}, version=VERSION)
