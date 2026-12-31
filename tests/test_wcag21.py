"""The WCAG 2.1 A and AA report: the right 50 rules, honest words, and pictures that are of
the finding they stand beside."""

import json
from pathlib import Path
from typing import Any

import pytest
from a11y_lens.colors.contrast import LARGE_TEXT_POINTS
from a11y_lens.module import Step
from journey_core.screen import Observation
from journey_core.testing import PNG, FakeLLM, el, failing

from journey import pipeline, wcag21
from journey.builder.problems import _place, problems
from journey.cli import main
from journey.config import load_settings
from journey.wcag21 import BY_HAND, CLEAR, LOOK, PROBLEM, Picture, Problem, Report, lay_out
from test_builder import APP, BOOK, Platform, Workspace, app_with_run, write_json

RULES = {"colours": {"contrast": ("1.4.3",)}, "reader": {"small_target": ("2.5.8",),
                                                         "unlabeled": ("4.1.2",)}}


def status(rows: tuple[wcag21.Row, ...], rule: str) -> str:
    return next(r.status for r in rows if r.rule.id == rule)


def test_it_lists_the_50_rules_of_wcag_2_1_and_none_that_came_later() -> None:
    ids = [c.id for c in wcag21.WCAG21_AA]
    assert len(ids) == len(set(ids)) == 50
    assert sorted(c.level for c in wcag21.WCAG21_AA) == ["A"] * 30 + ["AA"] * 20
    assert ids == sorted(ids, key=lambda i: [int(n) for n in i.split(".")])
    assert "4.1.1" in ids                                    # gone from 2.2, still in 2.1
    assert not {"2.4.11", "2.5.7", "2.5.8", "3.2.6", "3.3.7", "3.3.8"} & set(ids)   # new in 2.2
    assert all(c.means and c.by_hand for c in wcag21.WCAG21_AA)


def test_the_contrast_rule_says_the_size_the_check_counts_as_large_text() -> None:
    contrast = next(c for c in wcag21.WCAG21_AA if c.id == "1.4.3")
    assert f"from {LARGE_TEXT_POINTS} dp" in contrast.means


def test_every_rule_has_one_of_four_answers() -> None:
    rows = lay_out([Problem("colours", "contrast", "grey on grey", breaks=False)], RULES,
                   ran={"colours", "reader"})
    assert status(rows, "1.4.3") == LOOK
    assert status(rows, "4.1.2") == CLEAR
    assert status(rows, "1.2.2") == BY_HAND                  # no check covers captions
    rows = lay_out([Problem("colours", "contrast", "grey on grey")], RULES, ran=())
    assert status(rows, "1.4.3") == PROBLEM


def test_a_check_that_did_not_finish_leaves_its_rule_to_a_person_and_says_so() -> None:
    row = next(r for r in lay_out([], RULES, ran=(), partly={"reader": "1 of 2 journeys"})
               if r.rule.id == "4.1.2")
    assert row.status == BY_HAND
    assert "reader (1 of 2 journeys)" in row.why


def test_a_rule_that_is_only_in_2_2_is_left_out() -> None:
    rows = lay_out([Problem("reader", "small_target", "tiny")], RULES, ran=("reader",))
    assert not any(r.problems for r in rows)


def test_the_first_ones_shown_are_different_problems() -> None:
    a = [Problem("colours", "contrast", f"“word {n}”", where="Home") for n in range(3)]
    b = Problem("colours", "contrast", "“other”", where="Settings")
    marks = Problem("colours", "contrast", "“![”", where="Editor", journeys=("x", "y"))
    minor = Problem("colours", "contrast", "“faint”", where="About", breaks=False)
    order = wcag21.report.varied([minor, marks, *a, b])
    assert {p.where for p in order[:2]} == {"Home", "Settings"}
    assert order[-2:] == (marks, minor)


def test_the_page_never_says_the_app_complies_and_escapes_what_it_shows() -> None:
    bad = Problem("colours", "contrast", "<script>x</script> (affects: protan)", "Home",
                  by_model=True, journeys=("Open it",), picture=Picture(b"jpeg", (1, 2, 3, 4)))
    page = wcag21.html(Report("A & B", "iPhone", rows=lay_out([bad], RULES, ran=())))
    assert "does not say the app complies" in page
    assert "<script>" not in page
    assert "A &amp; B" in page
    assert "Likely breaks the rule" in page
    assert "red-weak sight" in page
    assert 'class="box"' in page
    assert "http://" not in page
    assert "https://" not in page


def test_a_finding_many_journeys_show_is_one_problem() -> None:
    def result(severity: str, detail: str) -> dict[str, Any]:
        return {"module": "colours", "walk": "light", "run": "r", "verdict": "fails",
                "findings": [{"kind": "contrast", "severity": severity, "detail": detail,
                              "where": "step 2 · Home"}]}
    found = problems({"journeys": {
        "a": {"name": "A", "results": {"colours": result("minor", "faint")}},
        "b": {"name": "B", "results": {"colours": result("serious", "faint"),
                                       "colours:dark": result("hint", "not one")}}}})
    assert [(p.journeys, p.breaks, p.where) for p in found] == [(("A", "B"), True, "Home")]


def test_a_place_is_marked_only_when_it_is_the_only_one() -> None:
    def step(*tops: int) -> Step:
        saves = tuple(el(n, "Save", bounds=(100, top, 300, top + 100))
                      for n, top in enumerate(tops))
        return Step("Home", Observation(png=PNG, foreground="app", size=(1000, 2000),
                                        elements=saves))
    assert _place(step(200), "“Save”: 2 to 1") == (10, 10, 20, 5)
    assert _place(step(200, 900), "“Save”: 2 to 1") is None
    assert _place(step(200), "“Send”: 2 to 1") is None
    assert _place(step(200), "nothing quoted") is None


@pytest.mark.parametrize("ending", ["html", "md", "json"])
def test_the_wcag_command(tmp_path: Path, monkeypatch: Any, capsys: Any, ending: str) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))
    assert main(["wcag", "wikipedia"]) == 2                  # nothing judged yet: says so
    space = Workspace(tmp_path).app(APP, Platform.ANDROID)
    app_with_run(space.root)
    write_json(space.book, {"app": APP.id, "platform": "android", **BOOK})
    assert main(["build", "wikipedia", "--with", "keys", "--no-walk"]) == 0
    assert main(["wcag", "wikipedia", "--save", str(tmp_path / "x.pdf")]) == 2
    capsys.readouterr()
    file = tmp_path / f"x.{ending}"
    assert main(["wcag", "wikipedia", "--save", str(file)]) == 0
    assert "Problem found: " in capsys.readouterr().out
    text = file.read_text()
    assert "2.1.1" in text
    assert "3.3.4" in text
    if ending == "json":
        assert len(json.loads(text)["rows"]) == 50


# ---- the same problem on many screens, told once ----------------------------------------
BOTH = {"colours": {"contrast": ("1.4.3",), "seen": ("1.4.3",), "colour_only": ("1.4.1",)}}


def grey(n: int, **more: Any) -> Problem:
    return Problem("colours", "contrast", f"“1:2{n} PM”: 4.22 to 1", where=f"Stop {n}",
                   journeys=(f"task {n}",), **more)


SEEN = Problem("colours", "seen", "Grey times are faint", where="Stops", by_model=True,
               breaks=False, journeys=("task 9",))
DOTS = Problem("colours", "colour_only", "Dots differ by colour only", where="Map",
               by_model=True)


def test_repeats_become_one_problem_that_keeps_what_they_all_say() -> None:
    listed = wcag21.reported([DOTS, SEEN, grey(1), grey(2, blocks=True)], BOTH)
    assert "## Rule 1.4.1\n1. [described] Dots" in wcag21.question(listed, BOTH)
    numbers = [n for n, p in enumerate(listed, 1) if p is not DOTS]
    groups = wcag21.groups_of({"groups": [{"title": "Grey times", "findings": numbers}]}, listed)
    out = wcag21.merged(listed, groups, BOTH)
    assert len(out) == 2
    assert DOTS.detail in {p.detail for p in out}
    one = next(p for p in out if p.title == "Grey times")
    assert (one.breaks, one.blocks, one.by_model) == (True, True, False)   # the worst of them
    assert set(one.screens) == {"Stop 1", "Stop 2", "Stops"}
    assert len(one.journeys) == 3
    assert len(one.others) == 2                              # nothing is thrown away


@pytest.mark.parametrize("answer", [
    {}, {"groups": None}, {"groups": ["x", {"title": "t"}]},
    {"groups": [{"title": "all", "findings": [1, 1, 2, 3, 4, 99, -1, True]}]},
    {"groups": [{"title": "a", "findings": [1, 2]}, {"title": "b", "findings": [2, 1]}]}])
def test_no_answer_can_lose_a_finding_or_change_what_a_rule_says(answer: Any) -> None:
    listed = wcag21.reported([DOTS, SEEN, grey(1), grey(2)], BOTH)
    out = wcag21.merged(listed, wcag21.groups_of(answer, listed), BOTH)
    assert sorted(d for p in out for d in (p.detail, *p.others)) == \
        sorted(p.detail for p in listed)

    def said(problems: list[Problem]) -> list[str]:
        return [r.status for r in lay_out(problems, BOTH, ran=())]
    assert said(out) == said(listed)


def test_the_short_list_is_on_top_and_only_when_repeats_were_put_together() -> None:
    rows = lay_out(wcag21.merged([grey(1), grey(2), DOTS], [wcag21.Group(
        "Grey <times>", tuple(wcag21.key(grey(n)) for n in (1, 2)))], BOTH), BOTH, ran=())
    report = Report("App", "Android", rows=rows, merged=True)
    page, table = wcag21.html(report), wcag21.markdown(report)
    assert "What to fix (2)" in page
    assert "Grey &lt;times&gt;" in page
    assert "<times>" not in page
    assert "2 screens, 2 tasks" in page
    assert "Seen on 2 screens in all" in page
    assert page.index("What to fix") < page.index("Problem found (")
    assert "1. Grey <times> (rule 1.4.3; measured; 2 screens, 2 tasks)" in table
    assert "What to fix" not in wcag21.html(Report("App", "Android", rows=rows))


def test_the_model_is_asked_once_and_never_by_a_report_that_was_not_told_to(
        tmp_path: Path) -> None:
    app_with_run(Workspace(tmp_path).app(APP, Platform.ANDROID).root)
    ctx = pipeline.Context(load_settings({}), Workspace(tmp_path), APP, Platform.ANDROID)
    found = [grey(1), grey(2)]

    def merge(answer: Any, problems: list[Problem], ask: bool = True) -> Any:
        llm = FakeLLM(lambda _: answer)
        out, why = pipeline.merge_repeats(ctx, problems, BOTH, ask, llm)
        return len(out), bool(why), len(llm.requests)
    assert merge({}, found, ask=False) == (2, True, 0)
    assert merge({}, [grey(1)]) == (1, False, 0)             # one finding: nothing to ask
    assert merge(failing(), found)[:2] == (2, True)          # no answer: listed as they are
    same = {"groups": [{"title": "Grey times", "findings": [1, 2]}]}
    assert merge(same, found) == (1, False, 1)
    assert merge(same, found, ask=False) == (1, False, 0)    # kept
    assert merge({"groups": []}, [*found, grey(3)]) == (3, False, 1)     # a new one: asked
