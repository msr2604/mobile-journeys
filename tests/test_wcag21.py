"""The WCAG 2.1 A and AA report: the right 50 rules, honest words, and pictures that are of
the finding they stand beside."""

import json
from pathlib import Path
from typing import Any

import pytest
from a11y_lens.module import Step
from journey_core.screen import Observation
from journey_core.testing import PNG, el

from journey import wcag21
from journey.builder.problems import _place, problems
from journey.cli import main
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
