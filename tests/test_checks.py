"""What the smaller modules are made of: reading order, layout, motion, keys, words, and
the scorecard."""

from typing import Any

from a11y_lens import modules
from journey_core.llm import Request
from journey_core.screen import Element, Observation
from journey_core.testing import PNG, FakeClock, FakeLLM, el

from journey.scorecard import CRITERIA, Evidence, build, markdown


def screen(*elements: Element) -> Observation:
    return Observation(png=PNG, elements=elements, foreground="com.example", size=(1080, 2400))


# ---- reading order -------------------------------------------------------------------------




# ---- a walk by ear ---------------------------------------------------------------------------


# ---- layout: does it fit with large text -----------------------------------------------------


def looker(findings: list[dict[str, Any]], seen: list[Request]) -> FakeLLM:
    def answer(request: Request) -> dict[str, Any]:
        seen.append(request)
        return {"findings": findings, "summary": "one line"}

    return FakeLLM(answer, cost_usd=0.02)




# ---- motion and time -----------------------------------------------------------------------
def frames(*labels: tuple[str, ...]) -> list[Observation]:
    return [screen(*(el(i, label, bounds=(0, 200 * i, 1080, 200 * i + 150))
                     for i, label in enumerate(row))) for row in labels]


def watcher(shown: list[Observation]) -> tuple[Any, Any, Any]:
    clock = FakeClock()
    script = iter(shown)
    last = [shown[0]]

    def look() -> Observation:
        last[0] = next(script, last[0])
        return last[0]

    def start() -> float:
        return float(clock.t)

    return look, clock.advance, start












# ---- keyboard and switch ---------------------------------------------------------------------
def focusable(index: int, label: str, can: bool = True, **more: Any) -> Element:
    return el(index, label, focusable=can, bounds=(0, 200 * index, 1080, 200 * index + 150),
              **more)












# ---- plain words ---------------------------------------------------------------------------




# ---- the scorecard ---------------------------------------------------------------------------
def test_each_rule_fails_is_clear_or_was_not_checked() -> None:
    no_name = "a button with no name"
    evidence = [Evidence("unlabeled_image", "reader", "Save an article", "Home", no_name),
                Evidence("unlabeled_image", "reader", "Open tabs", "Home", no_name),
                Evidence("contrast", "colours", "Save an article", "Settings",
                         "\"Hint\": 2.1 to 1")]
    card = build(evidence, modules.rules(), {"reader", "colours"})
    by_id = {r.id: r for r in card.rows}
    names = by_id["4.1.2"]
    # the same button seen in two journeys is one finding, seen in two journeys
    assert (names.status, names.findings, names.journeys) == ("fails", 1, 2)
    assert by_id["1.1.1"].status == "fails"                 # one finding can break two rules
    assert by_id["1.4.3"].examples == ["Save an article · Settings: \"Hint\": 2.1 to 1"]
    assert by_id["2.5.8"].status == "no problem found"      # the screen reader check covers it
    assert by_id["2.1.1"].status == "not checked"           # the keyboard check did not run
    assert card.counts["fails"] == 3
    assert sum(card.counts.values()) == len(CRITERIA)


def test_a_rule_fails_only_on_a_finding_that_breaks_it() -> None:
    """A module says which of its findings break a rule and which are a place for a person
    to look. One of the second kind does not turn a rule red."""
    faint_edge = Evidence("field_contrast", "colours", "Search", "Home", "edge 1.2 to 1",
                          breaks=False)
    weak_icon = Evidence("icon_contrast", "colours", "Search", "Home", "icon 2.0 to 1")
    look = {r.id: r for r in build([faint_edge], modules.rules(), {"colours"}).rows}
    assert (look["1.4.11"].status, look["1.4.11"].findings) == ("to look at", 1)
    both = {r.id: r for r in build([faint_edge, weak_icon], modules.rules(), {"colours"}).rows}
    assert both["1.4.11"].status == "fails"                 # one that breaks it is enough
    # how many fail is told apart from how many are only to look at, failures shown first
    assert (both["1.4.11"].findings, both["1.4.11"].failing) == (2, 1)
    assert "icon 2.0" in both["1.4.11"].examples[0]
    table = markdown(build([faint_edge, weak_icon], modules.rules(), {"colours"}))
    assert "1 fail, 1 to look at" in table
    assert build([faint_edge], modules.rules(), {"colours"}).counts["to look at"] == 1


def test_a_finding_is_laid_against_the_rule_it_is_really_about() -> None:
    rules = modules.rules()
    # a swipe only a finger can make: no single tap does it (2.5.1), and no key (2.1.1)
    assert rules["keys"]["gesture"] == ("2.5.1", "2.1.1")
    assert rules["keys"]["held"] == ("2.1.1",)              # a long press is no pointer gesture
    # a message that goes away is about time; whether a screen reader hears of it (4.1.3)
    # is not something watching the screen can tell
    assert rules["motion"]["vanishing_message"] == ("2.2.1",)
    assert "4.1.3" not in {c.id for c in CRITERIA}


def test_a_kind_on_two_rules_counts_on_both() -> None:
    swipe = Evidence("gesture", "keys", "Open tabs", "Tabs", "a sideways swipe", breaks=False)
    by_id = {r.id: r for r in build([swipe], modules.rules(), {"keys"}).rows}
    assert [(by_id[rule].status, by_id[rule].findings) for rule in ("2.5.1", "2.1.1")] == [
        ("to look at", 1), ("to look at", 1)]




def test_only_an_unclear_input_error_is_laid_against_error_suggestion() -> None:
    """3.3.3 is about an input error: what was typed or chosen was not accepted. A
    permission note or "Reading list exported" is no such error, and the same thing under
    two names is not two parts with one function (3.2.4): both stay findings, off the card."""
    words = modules.rules()["words"]
    assert words["unclear_input_error"] == ("3.3.3",)
    assert "unclear_error" not in words
    assert "two_names" not in words
    error = Evidence("unclear_input_error", "words", "Sign up", "Form", "\"Invalid input\"")
    other = Evidence("unclear_error", "words", "Places", "Map", "\"Please try again\"")
    by_id = {r.id: r for r in build([error, other], modules.rules(), {"words"}).rows}
    assert (by_id["3.3.3"].level, by_id["3.3.3"].status, by_id["3.3.3"].findings) == (
        "AA", "fails", 1)
    assert "3.3.1" not in by_id
    assert "3.2.4" not in by_id




def test_faint_text_and_parts_fall_under_their_rules_and_what_vanishes_is_off_the_card() -> None:
    rules = modules.rules()["colours"]
    assert rules["low_contrast_text"] == ("1.4.3",)         # faint text: Contrast (Minimum)
    assert rules["low_contrast_part"] == ("1.4.11",)        # a faint icon or outline
    found = [Evidence(kind, "colours", "Search", "Home", kind, breaks=False)
             for kind in ("low_contrast_text", "low_contrast_part", "vanishes")]
    by_id = {r.id: r for r in build(found, modules.rules(), {"colours"}).rows}
    assert [by_id[rule].findings for rule in ("1.4.3", "1.4.11", "1.4.1")] == [1, 1, 0]


def test_a_faint_thing_saved_before_text_and_parts_were_told_apart_stays_under_1_4_11() -> None:
    # which it was is not saved: it keeps its old rule rather than counting on two
    assert modules.rules()["colours"]["low_contrast"] == ("1.4.11",)
    old = Evidence("low_contrast", "colours", "Search", "Home", "faint", breaks=False)
    by_id = {r.id: r for r in build([old], modules.rules(), {"colours"}).rows}
    assert (by_id["1.4.11"].findings, by_id["1.4.3"].findings) == (1, 0)


def test_nothing_is_called_met_and_the_table_can_be_pasted() -> None:
    card = build([], modules.rules(), set())
    assert {r.status for r in card.rows} == {"not checked"}
    text = markdown(build([Evidence("moves", "motion", "Home", "", "kept moving | 8 s")],
                          modules.rules(),
                          {"motion"}), "Scorecard: Demo")
    assert text.startswith("# Scorecard: Demo")
    assert "| 2.2.2 Pause, Stop, Hide | A |" in text
    assert "kept moving / 8 s" in text         # a bar in an example cannot break the table
    assert "not a claim" in text.lower() or "evidence against a rule" in text.lower()


def test_every_rule_says_what_it_asks_and_has_a_level_and_its_own_number() -> None:
    assert all(c.means and c.level in ("A", "AA", "AAA") for c in CRITERIA)
    assert len({c.id for c in CRITERIA}) == len(CRITERIA)










def test_every_rule_a_module_names_is_on_the_scorecard() -> None:
    """A rule the scorecard does not know would be silently dropped from it."""
    known = {c.id for c in CRITERIA}
    named = {rule for kinds in modules.rules().values() for ids in kinds.values() for rule in ids}
    assert named <= known, named - known
    assert named == known                      # and no rule is listed that nothing speaks to
    card = build([], modules.rules(), set())
    assert [r.id for r in card.rows] == [c.id for c in CRITERIA]
    assert all(r.covered_by for r in card.rows)


def test_a_module_joins_the_scorecard_by_naming_rules_alone() -> None:
    rules = {"mine": {"faint": ("1.4.3",)}}
    card = build([Evidence("faint", "mine", "A journey", "Home", "grey on grey"),
                  Evidence("unknown_kind", "mine", "A journey", "Home", "not counted")],
                 rules, {"mine"})
    assert [(r.id, r.status, r.findings, r.covered_by) for r in card.rows] == [
        ("1.4.3", "fails", 1, ("mine",))]








