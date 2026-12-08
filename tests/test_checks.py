"""What the smaller modules are made of: reading order, layout, motion, keys, words, and
the scorecard."""

from typing import Any

import pytest
from a11y_lens import modules
from a11y_lens.keys import Step as KeyStep
from a11y_lens.keys import check as check_keys
from a11y_lens.layout import fit
from a11y_lens.layout import review as review_layout
from a11y_lens.motion import watch
from a11y_lens.screenreader import ByEar, audit
from a11y_lens.words import review, texts_of
from journey_core.llm import Request
from journey_core.screen import Element, Observation
from journey_core.testing import PNG, FakeClock, FakeLLM, el

from journey.scorecard import CRITERIA, Evidence, build, markdown


def screen(*elements: Element) -> Observation:
    return Observation(png=PNG, elements=elements, foreground="com.example", size=(1080, 2400))


# ---- reading order -------------------------------------------------------------------------
def test_a_screen_read_top_to_bottom_has_no_order_jump() -> None:
    report = audit(screen(el(0, "Title", clickable=False, bounds=(0, 100, 1080, 300)),
                          el(1, "Open", bounds=(0, 400, 540, 600)),
                          el(2, "Share", bounds=(540, 400, 1080, 600)),     # same row: fine
                          el(3, "Home", bounds=(0, 2200, 1080, 2400))))
    assert [f for f in report.findings if f.kind == "order_jump"] == []


def test_going_back_up_the_screen_is_an_order_jump() -> None:
    report = audit(screen(el(0, "Article text", clickable=False, bounds=(0, 600, 1080, 2000)),
                          el(1, "Back to the list", bounds=(0, 100, 400, 300))))   # read second
    jumps = [f for f in report.findings if f.kind == "order_jump"]
    assert len(jumps) == 1
    assert "goes back up the screen to \"Back to the list, button\"" in jumps[0].detail


# ---- a walk by ear ---------------------------------------------------------------------------
def test_by_ear_the_agent_gets_what_is_read_out_and_no_picture() -> None:
    view = ByEar()
    text, pictures = view.describe(screen(
        el(0, "Search Wikipedia", bounds=(0, 100, 1080, 300)),
        el(1, "", cls="android.widget.ImageButton", bounds=(900, 400, 1080, 600)),
        el(2, "Results", cls="android.widget.ListView", clickable=False, scrollable=True,
           bounds=(0, 700, 1080, 2400))))
    assert pictures == ()
    assert "[0] Search Wikipedia, button" in text
    assert "[1] unlabeled, button" in text
    assert "can be scrolled" in text
    assert view.points is False
    assert "no picture" in view.rules
    assert "finds nothing to read" in view.describe(screen())[0]


# ---- layout: does it fit with large text -----------------------------------------------------
def test_text_past_the_edge_and_texts_running_into_each_other_do_not_fit() -> None:
    problems = fit(screen(
        el(0, "A long button label", bounds=(700, 100, 1300, 300)),               # past the side
        el(1, "Total", clickable=False, bounds=(40, 500, 600, 600)),
        el(2, "$12.00", clickable=False, bounds=(450, 500, 900, 600)),            # into "Total"
        el(3, "Row", clickable=False, bounds=(0, 800, 1080, 1000)),
        el(4, "Inside the row", clickable=False, bounds=(40, 820, 600, 980))))    # contained: fine
    assert [(p.kind, p.index, p.certain) for p in problems] == [("off_screen", 0, True),
                                                                ("overlap", 1, False)]
    assert "\"Total\" and \"$12.00\" may run into each other" in problems[1].detail


def looker(findings: list[dict[str, Any]], seen: list[Request]) -> FakeLLM:
    def answer(request: Request) -> dict[str, Any]:
        seen.append(request)
        return {"findings": findings, "summary": "one line"}

    return FakeLLM(answer, cost_usd=0.02)


def test_the_large_text_verdict_is_set_from_what_code_and_the_model_found() -> None:
    seen: list[Request] = []
    cut = {"kind": "cut_off", "where": "Save button", "what": "reads 'Sa...'",
           "severity": "serious"}
    result = review_layout(looker([cut], seen), PNG, screen(el(0, "Save")))
    assert len(seen[0].images) == 1
    assert result.verdict == "fails"
    assert result.seen[0].kind == "cut_off"
    assert review_layout(looker([], []), PNG).verdict == "passes"
    minor = {**cut, "severity": "minor"}
    assert review_layout(looker([minor], []), PNG).verdict == "check"
    off = screen(el(0, "Wide", bounds=(900, 0, 1400, 100)))
    assert review_layout(looker([], []), PNG, off).verdict == "fails"      # code is certain
    # two boxes that overlap are only a place to look: the model did not confirm it
    asked: list[Request] = []
    maybe = screen(el(0, "A paragraph with a link", clickable=False, bounds=(0, 0, 900, 200)),
                   el(1, "a link", clickable=False, bounds=(700, 100, 1000, 300)))
    unconfirmed = review_layout(looker([], asked), PNG, maybe)
    assert (unconfirmed.verdict, unconfirmed.problems) == ("passes", [])
    assert "often innocent" in asked[0].prompt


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


def test_a_still_screen_has_nothing_to_report() -> None:
    look, sleep, now = watcher(frames(("Home", "Search")))
    motion = watch(look, sleep, now, seconds=4, interval=0.5)
    assert (motion.changes, motion.findings) == (0, [])


def test_content_that_keeps_changing_for_more_than_five_seconds_needs_a_pause() -> None:
    slides = frames(*[(f"Slide {n}",) for n in range(30)])
    look, sleep, now = watcher(slides)
    motion = watch(look, sleep, now, seconds=8, interval=0.5)
    assert motion.moving_for > 5
    assert [f.kind for f in motion.findings] == ["moves"]      # the slides are not "messages"
    paused = [screen(*o.elements, el(9, "Pause", bounds=(0, 2000, 300, 2200))) for o in slides]
    look, sleep, now = watcher(paused)
    assert watch(look, sleep, now, seconds=8, interval=0.5).findings == []


def test_how_long_a_screen_moved_is_read_off_the_clock() -> None:
    """A carousel that turns every three seconds shows two changes in eight seconds: it is
    watched on until it can be said that it moves. And a look that takes a second (a real
    phone) does not make a moving screen look still."""
    slow = [frame for n in range(12) for frame in frames((f"Slide {n}",)) * 6]   # every 3 s
    look, sleep, now = watcher(slow)
    carousel = watch(look, sleep, now, seconds=8, interval=0.5)
    assert carousel.moving_for > 5
    assert carousel.watched < 12                             # only as long as it takes to say
    assert [f.kind for f in carousel.findings] == ["moves"]

    clock = FakeClock()
    slides = iter(frames(*[(f"Slide {n}",) for n in range(40)]))

    def costly() -> Observation:
        clock.advance(1.0)                                   # the look itself takes a second
        return next(slides)

    busy = watch(costly, clock.advance, lambda: float(clock.t), seconds=8, interval=0.5)
    assert busy.moving_for > 5
    assert [f.kind for f in busy.findings] == ["moves"]

    twice = frames(("Home",), ("Home", "A"), ("Home", "A"), ("Home", "A"), ("Home", "A"),
                   ("Home", "A"), ("Home", "A"), ("Home", "A", "B"))
    look, sleep, now = watcher(twice)
    updated = watch(look, sleep, now, seconds=8, interval=0.5)
    assert (updated.changes, updated.moving_for) == (2, 0.0)   # updated twice: not moving
    assert watch(*watcher(frames(("Home",))), seconds=8, interval=0.5).watched == 8.0


@pytest.mark.parametrize(("name", "pauses"), [
    ("Pause", True), ("Stop", True), ("Pause animation", True), ("Play/Pause", True),
    ("Close", True), ("Close search", False), ("Playlists", False), ("Play Store", False),
    ("Skip to content", False), ("Stopwatch", False),
])
def test_only_a_control_that_says_so_counts_as_a_way_to_pause(name: str, pauses: bool) -> None:
    slides = [screen(*o.elements, el(9, name, bounds=(0, 2000, 300, 2200)))
              for o in frames(*[(f"Slide {n}",) for n in range(30)])]
    found = watch(*watcher(slides), seconds=8, interval=0.5).findings
    assert (found == []) is pauses


def test_a_message_that_goes_away_by_itself_is_reported_with_how_long_it_stayed() -> None:
    home, saved = ("Home",), ("Home", "Saved to list. Undo")
    look, sleep, now = watcher(frames(home, saved, saved, saved, saved, home))
    motion = watch(look, sleep, now, seconds=6, interval=0.5)
    found = motion.findings
    assert [f.kind for f in found] == ["vanishing_message"]
    assert "Saved to list. Undo" in found[0].detail
    assert found[0].seconds == 2.0


# ---- keyboard and switch ---------------------------------------------------------------------
def focusable(index: int, label: str, can: bool = True, **more: Any) -> Element:
    return el(index, label, focusable=can, bounds=(0, 200 * index, 1080, 200 * index + 150),
              **more)


def test_a_control_that_cannot_take_focus_blocks_a_keyboard_user() -> None:
    home = screen(focusable(0, "Search"), focusable(1, "Menu", can=False))
    fine = check_keys([KeyStep(home, "tap", 0, "Home")])
    assert fine.verdict == "can be done"
    stuck = check_keys([KeyStep(home, "tap", 0, "Home"), KeyStep(home, "tap", 1, "Home")])
    assert stuck.verdict == "blocked"
    assert "blocked at step 2 (Home)" in stuck.summary
    assert "\"Menu\" does not say it can take focus" in stuck.steps[1].why
    assert "switch" not in stuck.steps[1].why       # Switch Access does not go by key focus


def test_a_tap_on_a_point_with_no_element_leaves_the_keyboard_check_open() -> None:
    """Nothing says whether a key can reach what was tapped there: the journey is not
    said to be doable, and the summary says what was left out."""
    home = screen(focusable(0, "Search"))
    result = check_keys([KeyStep(home, "tap", 0, "Home"), KeyStep(home, "tap", -1, "Home")])
    assert result.verdict == "hard"
    assert "1 taps on a point with no element under it were not checked" in result.summary


def test_a_long_press_or_a_sideways_swipe_only_a_finger_can_make_needs_another_way() -> None:
    home = screen(focusable(0, "Moon"))
    result = check_keys([KeyStep(home, "tap", 0, "List"), KeyStep(home, "long_press", 0, "List"),
                         KeyStep(home, "scroll", name="Gallery", direction="left"),
                         KeyStep(home, "scroll", name="List", direction="down")])
    assert result.verdict == "hard"
    assert [s.outcome for s in result.steps] == ["ok", "held", "gesture", "skipped"]


def test_a_gesture_the_screen_offers_to_keys_and_switches_is_fine() -> None:
    """A control that says it takes a long press can be long-pressed with a held Enter key
    or from a switch's menu; something that says it scrolls can be scrolled with keys."""
    row = focusable(0, "Moon", long_clickable=True)
    pager = el(1, "", clickable=False, scrollable=True, bounds=(0, 300, 1080, 2000))
    home = screen(row, pager)
    result = check_keys([KeyStep(home, "long_press", 0, "List"),
                         KeyStep(home, "scroll", name="Gallery", direction="left"),
                         KeyStep(home, "scroll", 1, "Gallery", direction="right")])
    assert result.verdict == "can be done"
    assert [s.outcome for s in result.steps] == ["ok", "ok", "ok"]


def test_a_screen_that_does_not_say_what_takes_focus_is_not_judged() -> None:
    old = screen(el(0, "Search"), el(1, "Menu"))                     # no focusable flags at all
    assert check_keys([KeyStep(old, "tap", 0, "Home")]).verdict == "not checked"


# ---- plain words ---------------------------------------------------------------------------
def test_each_text_is_judged_once_under_the_screen_it_first_appears_on() -> None:
    seen: list[Request] = []
    jargon = {"kind": "jargon", "screen": "Settings", "words": "Sync", "why": "insider word",
              "plainer": "Keep in step", "severity": "minor"}
    result = review(looker([jargon], seen), [("Home", ["Search", "Sync"]),
                                             ("Settings", ["Sync", "Sign out"])])
    assert seen[0].prompt.count("- Sync") == 1
    assert "== Settings ==\n- Sign out" in seen[0].prompt
    assert seen[0].images == ()
    assert (result.verdict, result.seen[0].plainer) == ("check", "Keep in step")
    serious = {**jargon, "kind": "unclear_error", "severity": "serious"}
    assert review(looker([serious], []), [("Home", ["Error 5"])]).verdict == "fails"
    assert review(looker([], []), []).verdict == "passes"            # no words, no call


def test_a_screens_texts_are_listed_once_each() -> None:
    texts = texts_of([el(0, "Save"), el(1, "Save"), el(2, "", desc="More options"), el(3, "")])
    assert texts == ["Save", "More options"]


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


def test_a_state_or_a_thing_told_only_by_colour_is_use_of_color_not_contrast() -> None:
    # Understanding 1.4.11: states told apart by colour alone fail 1.4.1, not 1.4.11
    rules = modules.rules()["colours"]
    assert rules["states_look_alike"] == ("1.4.1",)
    # hard to see for people who see colour differently: a finding, but not meaning told by
    # colour alone, and no A or AA rule asks for it
    assert "vanishes" not in rules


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


def test_controls_with_one_name_are_a_label_matter() -> None:
    # names need not be unique for 4.1.2, and 2.4.4 is about links read in their context
    assert modules.rules()["reader"]["same_label"] == ("2.4.6",)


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


@pytest.mark.parametrize("words", ["pause", "Stop", "Close ad"])
def test_a_way_to_pause_is_recognised_by_its_name(words: str) -> None:
    moving = [screen(el(0, f"Slide {n}", bounds=(0, 0, 1080, 300)),
                     el(1, words, bounds=(0, 400, 300, 600))) for n in range(30)]
    look, sleep, now = watcher(moving)
    assert watch(look, sleep, now, seconds=8, interval=0.5).findings == []


def test_two_columns_read_one_after_the_other_are_not_an_order_jump() -> None:
    """"123 / Followers | 45 / Following": from the foot of one column to the head of the
    next is how columns are read."""
    report = audit(screen(
        el(0, "123", clickable=False, bounds=(0, 400, 540, 500)),
        el(1, "Followers", clickable=False, bounds=(0, 500, 540, 600)),
        el(2, "45", clickable=False, bounds=(540, 400, 1080, 500)),
        el(3, "Following", clickable=False, bounds=(540, 500, 1080, 600))))
    assert [f for f in report.findings if f.kind == "order_jump"] == []


def test_text_that_is_replaced_where_it_stood_is_not_a_vanished_message() -> None:
    loading = screen(el(0, "Loading...", clickable=False, bounds=(0, 400, 1080, 600)))
    loaded = screen(el(0, "Moon", clickable=False, bounds=(0, 400, 1080, 600)))
    look, sleep, now = watcher([loading, loading, loaded])
    assert watch(look, sleep, now, seconds=4, interval=0.5).findings == []
    clock_a = screen(el(0, "12:01", clickable=False, bounds=(0, 0, 200, 80)))
    clock_b = screen(el(0, "12:02", clickable=False, bounds=(0, 0, 200, 80)))
    look, sleep, now = watcher([clock_a, clock_a, clock_b])
    assert watch(look, sleep, now, seconds=4, interval=0.5).findings == []


def test_a_row_that_scrolls_sideways_may_reach_past_the_edge() -> None:
    chips = screen(el(0, "Trending", bounds=(900, 100, 1300, 200), in_list=True),
                   el(1, "A real overflow", bounds=(900, 400, 1300, 500)))
    assert [(p.kind, p.index) for p in fit(chips)] == [("off_screen", 1)]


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


def test_a_row_is_reached_through_its_list() -> None:
    """Rows of a list seldom take focus themselves: the list does, and arrow keys pick."""
    contents = screen(
        el(0, "", cls="android.widget.ListView", clickable=False, focusable=True,
           scrollable=True, bounds=(0, 200, 1080, 2000)),
        el(1, "Sun", cls="android.widget.LinearLayout", in_list=True, bounds=(0, 400, 1080, 560)),
        el(2, "Orphan", cls="android.widget.LinearLayout", in_list=False,
           bounds=(0, 2100, 1080, 2260)))
    assert check_keys([KeyStep(contents, "tap", 1, "Contents")]).verdict == "can be done"
    assert check_keys([KeyStep(contents, "tap", 2, "Contents")]).verdict == "blocked"


def test_two_separate_changes_are_not_one_long_motion() -> None:
    """Content that arrives, then something else that arrives six seconds later: the
    screen updated twice. Only change after change, with no still look between, is moving."""
    a, b, c = ("Home",), ("Home", "Feed"), ("Home", "Feed", "More")
    look, sleep, now = watcher(frames(a, b, *([b] * 11), c, c, c))
    motion = watch(look, sleep, now, seconds=8, interval=0.5)
    assert motion.changes == 2
    assert motion.moving_for < 1
    assert [f.kind for f in motion.findings] == []
    ticker = [("Home", f"Story {i}") for i in range(16)]
    look, sleep, now = watcher(frames(*ticker))
    moving = watch(look, sleep, now, seconds=8, interval=0.5)
    assert moving.moving_for > 5
    assert [f.kind for f in moving.findings] == ["moves"]


def test_a_loading_note_that_goes_away_is_not_a_vanishing_message() -> None:
    home, loading = ("Home",), ("Home", "Loading articles")
    look, sleep, now = watcher(frames(loading, loading, home, home, home, home))
    assert watch(look, sleep, now, seconds=3, interval=0.5).findings == []


def test_two_tall_columns_read_one_after_the_other_are_not_an_order_jump() -> None:
    """Labels down the left, values down the right, four rows each."""
    left = [el(i, name, clickable=False, bounds=(0, 200 + 150 * i, 500, 320 + 150 * i))
            for i, name in enumerate(("Name", "City", "Team", "Role"))]
    right = [el(4 + i, name, clickable=False, bounds=(540, 200 + 150 * i, 1040, 320 + 150 * i))
             for i, name in enumerate(("Ada", "Paris", "Core", "Dev"))]
    assert [f for f in audit(screen(*left, *right)).findings if f.kind == "order_jump"] == []
    # going back up to one thing far away, and not on down a column, is still a jump
    stray = [*left, el(4, "Help", clickable=False, bounds=(540, 0, 1040, 100))]
    assert len([f for f in audit(screen(*stray)).findings if f.kind == "order_jump"]) == 1
