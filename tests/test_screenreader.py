"""The screen-reader part: what is read out, what is wrong, and a journey walked by ear."""

from typing import Any

from fakes import PNG, FakeLLM, el
from journey.llm import Request
from journey.screen import Element, Observation
from journey.screenreader import StepView, announce, audit, find, stop_for, walk


def screen(*elements: Element) -> Observation:
    return Observation(png=PNG, elements=elements, foreground="com.example", size=(1080, 2400))


HOME = screen(
    el(0, "", cls="android.widget.FrameLayout", clickable=False, bounds=(0, 0, 1080, 2400)),
    el(1, "Search Wikipedia", bounds=(40, 200, 1040, 340)),
    el(2, "", cls="android.widget.ImageButton", bounds=(900, 60, 1040, 190)),         # no name
    el(3, "Dark", cls="android.widget.RadioButton", checkable=True, checked=True,
       bounds=(40, 400, 1040, 540)),
    el(4, "Saved", cls="android.widget.LinearLayout", bounds=(40, 600, 1040, 740)),
    el(5, "Saved", cls="android.widget.TextView", clickable=False, bounds=(60, 640, 400, 700)),
    el(6, "Today's featured article", cls="android.widget.TextView", clickable=False,
       bounds=(40, 800, 1040, 880)),
)


def test_each_stop_is_read_as_name_kind_and_state() -> None:
    heard = [s.text for s in announce(HOME.elements)]
    assert heard == ["Search Wikipedia, button", "unlabeled, button",
                     "Dark, radio button, checked", "Saved, button",
                     "Today's featured article"]         # the text inside "Saved" is not repeated


def test_a_control_with_no_name_blocks_and_vague_names_hinder() -> None:
    report = audit(screen(
        el(0, "", cls="android.widget.ImageButton", bounds=(0, 0, 200, 200)),
        el(1, "7", bounds=(300, 0, 500, 200)),                # a count, not a name
        el(2, "ic_more_24", bounds=(600, 0, 800, 200)),
        el(3, "Share", bounds=(0, 300, 200, 500)),
        el(4, "", cls="android.widget.ImageButton", enabled=False, bounds=(0, 600, 200, 800))))
    kinds = {(f.kind, f.severity, f.index) for f in report.findings}
    assert ("unlabeled", "blocks", 0) in kinds
    assert ("vague_label", "hinders", 1) in kinds          # a bare number says nothing
    assert ("vague_label", "hinders", 2) in kinds          # a resource name leaked through
    assert not [f for f in report.findings if f.index in (3, 4)]   # fine; disabled is skipped
    assert [f.index for f in report.findings if f.severity == "blocks"] == [0]


def test_controls_with_the_same_name_cannot_be_told_apart() -> None:
    report = audit(screen(*(el(i, "More options", bounds=(800, 300 * i, 1000, 300 * i + 200))
                            for i in range(3))))
    same = [f for f in report.findings if f.kind == "same_label"]
    assert len(same) == 1
    assert "3 controls" in same[0].detail


def test_a_small_target_is_measured_in_points() -> None:
    # on a 1080-pixel-wide phone a point is about 2.7 pixels: 54 pixels is about 20 points,
    # 80 pixels about 30
    report = audit(screen(el(0, "Close", bounds=(0, 0, 54, 54)),
                          el(1, "Help", bounds=(56, 0, 136, 80)),      # right beside it
                          el(2, "Open", bounds=(0, 200, 400, 400))))
    small = [f for f in report.findings if f.kind == "small_target"]
    tight = [f for f in report.findings if f.kind == "tight_target"]
    # the rule (WCAG 2.5.8) asks for 24 by 24; under 44 is only less than the platforms advise
    assert [f.index for f in small] == [0]
    assert "20 by 20 points; the rule asks for at least 24 by 24" in small[0].detail
    assert [f.index for f in tight] == [1]
    assert "30 by 30 points; the platforms advise at least 44 by 44" in tight[0].detail


def test_a_small_target_with_room_around_it_does_not_break_the_rule() -> None:
    """WCAG 2.5.8 lets a target under 24 points be when a circle 24 points across at its
    middle touches no other target. It is still less than the platforms advise."""
    alone = audit(screen(el(0, "Close", bounds=(500, 500, 554, 554)),
                         el(1, "Open", bounds=(0, 1200, 400, 1400))))
    kinds = {f.index: f.kind for f in alone.findings if "target" in f.kind}
    assert kinds == {0: "tight_target"}


def test_a_tiny_control_is_small_unless_an_edge_cut_it_off() -> None:
    """Eight points across in the middle of the screen is a target nobody can hit, not a
    sliver of something scrolled away. At the edge of the screen or of its list, it is."""
    wide = (0, 0, 1080, 2400)
    tiny = audit(screen(el(0, "", cls="android.widget.FrameLayout", clickable=False, bounds=wide),
                        el(1, "Dot", bounds=(500, 500, 522, 522)),
                        el(2, "Next", bounds=(524, 500, 624, 600))))
    assert [f.index for f in tiny.findings if f.kind == "small_target"] == [1]
    listed = el(0, "", cls="RecyclerView", clickable=False, scrollable=True,
                bounds=(0, 300, 1080, 2000))
    cut = audit(screen(listed, el(1, "Last row", bounds=(0, 1990, 1080, 2000)),
                       el(2, "Row", bounds=(0, 1700, 1080, 1990))))
    assert [f for f in cut.findings if "target" in f.kind] == []


def test_points_are_worked_out_from_the_shorter_side_whichever_way_the_phone_is_held() -> None:
    button = el(0, "Play", bounds=(100, 100, 230, 230))      # 48 points on a 1080-wide phone
    sideways = Observation(png=b"", elements=(button,), foreground="com.example",
                           size=(2400, 1080))
    assert [f for f in audit(sideways).findings if "target" in f.kind] == []
    assert audit(screen(el(0, "Close", bounds=(0, 0, 80, 80))), points_per_pixel=1.0).findings == []


def test_the_stop_for_a_tapped_text_is_the_control_around_it() -> None:
    stops = announce(HOME.elements)
    assert stop_for(5, HOME.elements, stops).text == "Saved, button"      # type: ignore[union-attr]
    assert stop_for(99, HOME.elements, stops) is None


def listener(picks: list[int], seen: list[Request]) -> FakeLLM:
    answers = iter(picks)

    def answer(request: Request) -> dict[str, Any]:
        seen.append(request)
        return {"pick": next(answers), "sure": True, "trouble": ""}

    return FakeLLM(answer, cost_usd=0.01)


def test_the_listener_gets_only_what_is_read_out_never_the_picture() -> None:
    seen: list[Request] = []
    pick = find(listener([1], seen), HOME, "the search screen", doing="look something up")
    assert (pick.index, pick.heard) == (1, "Search Wikipedia, button")
    assert seen[0].images == ()
    assert "1. Search Wikipedia, button" in seen[0].prompt
    assert "2. unlabeled, button" in seen[0].prompt
    assert "You want to get to: the search screen" in seen[0].prompt


def test_a_journey_every_step_of_which_is_found_can_be_done() -> None:
    seen: list[Request] = []
    result = walk(listener([1, 4], seen), "Read a saved article", "open the saved list", [
        StepView(HOME, "tap", target=1, name="Home", leads_to="Search"),
        StepView(HOME, "scroll", name="Home"),                       # needs no control
        StepView(HOME, "tap", target=5, name="Home", leads_to="Saved list")])
    assert result.verdict == "can be done"
    assert [s.outcome for s in result.steps] == ["found", "skipped", "found"]
    assert len(seen) == 2                                # the scroll cost no call
    assert result.cost_usd == 0.02
    assert "1 other controls on the way have no name" in result.summary


def test_a_needed_control_with_no_name_blocks_without_asking_the_model() -> None:
    seen: list[Request] = []
    result = walk(listener([], seen), "Open the menu", "", [
        StepView(HOME, "tap", target=2, name="Home", leads_to="Menu")])
    assert result.verdict == "blocked"
    assert result.steps[0].outcome == "unlabeled"
    assert "blocked at step 1 (Home)" in result.summary
    assert seen == []


def test_picking_another_control_is_misled_and_picking_none_is_lost() -> None:
    misled = walk(listener([1], []), "Saved", "", [
        StepView(HOME, "tap", target=4, name="Home", leads_to="Saved list")])
    assert (misled.verdict, misled.steps[0].outcome) == ("hard", "misled")
    assert misled.steps[0].picked == "Search Wikipedia, button"
    lost = walk(listener([-1], []), "Saved", "", [
        StepView(HOME, "tap", target=4, name="Home", leads_to="Saved list")])
    assert (lost.verdict, lost.steps[0].outcome) == ("blocked", "lost")


def test_a_journey_with_nothing_to_check_says_so() -> None:
    result = walk(listener([], []), "Scroll", "",
                  [StepView(HOME, "scroll"), StepView(HOME, "back")])
    assert result.verdict == "not checked"
    assert result.to_dict()["steps"][0]["outcome"] == "skipped"


def test_a_link_inside_a_sentence_and_a_cut_off_row_are_not_small_targets() -> None:
    """WCAG's target-size rule exempts links in running text; a sliver is scrolled away."""
    report = audit(screen(
        el(0, "The Moon is Earth's only", clickable=False, bounds=(40, 400, 700, 460)),
        el(1, "natural satellite", bounds=(700, 400, 1000, 460)),            # a link in the line
        el(2, "[20]", bounds=(1000, 400, 1060, 460)),                        # a reference mark
        el(3, "Next result", bounds=(0, 2396, 1080, 2400)),                  # 1.5 points showing
        el(4, "Close", bounds=(40, 800, 120, 880))))                         # a real small button
    small = [f.index for f in report.findings if f.kind in ("small_target", "tight_target")]
    vague = [f.index for f in report.findings if f.kind == "vague_label"]
    assert small == [4]
    assert vague == []                                   # "[20]" is read in its sentence


def test_a_switch_inside_its_row_is_read_with_the_row() -> None:
    """A settings row: the row is pressed, the switch in it shows the state. A screen reader
    says them as one item; they are not a button and a nameless switch."""
    row = el(0, "Show images", cls="android.widget.LinearLayout", bounds=(0, 400, 1080, 560))
    switch = el(1, "", cls="androidx.appcompat.widget.SwitchCompat", clickable=False,
                checkable=True, checked=True, bounds=(900, 440, 1040, 520))
    settings = screen(row, switch)
    assert [s.text for s in announce(settings.elements)] == ["Show images, switch, checked"]
    assert audit(settings).findings == []
    alone = screen(el(0, "", cls="android.widget.Switch", checkable=True,
                      bounds=(900, 440, 1040, 580)))
    assert [f.kind for f in audit(alone).findings] == ["unlabeled"]    # a switch with no row


def test_a_nameless_frame_around_other_items_is_not_a_stop() -> None:
    scrim = el(0, "", cls="android.view.View", bounds=(0, 0, 1080, 2400))
    inside = el(1, "Close", bounds=(40, 200, 400, 400))
    assert [s.text for s in announce((scrim, inside))] == ["Close, button"]
    assert audit(screen(scrim, inside)).findings == []


def test_the_kind_of_control_goes_by_whole_words_of_its_class() -> None:
    def kind(cls: str, **more: Any) -> str:
        return announce((el(0, "x", cls=cls, **more),))[0].role

    assert kind("android.widget.Switch") == "switch"
    assert kind("androidx.appcompat.widget.SwitchCompat") == "switch"
    assert kind("XCUIElementTypeSwitch") == "switch"
    assert kind("android.widget.ViewSwitcher") == "button"        # not a switch
    assert kind("android.widget.TableRow") == "button"            # not a tab
    assert kind("android.widget.ImageView", clickable=False) == "image"
    assert kind("android.widget.ImageButton") == "button"


def test_real_words_and_keypad_digits_are_not_vague_names() -> None:
    words = audit(screen(*(el(i, label, bounds=(0, 300 * i, 400, 300 * i + 200))
                           for i, label in enumerate(["None", "View", "Item", "Icon"]))))
    assert [f for f in words.findings if f.kind == "vague_label"] == []
    keypad = audit(screen(*(el(i, str(i), bounds=(300 * (i % 3), 300 * (i // 3),
                                                  300 * (i % 3) + 200, 300 * (i // 3) + 200))
                            for i in range(9))))
    assert [f for f in keypad.findings if f.kind == "vague_label"] == []


def test_a_small_button_at_the_end_of_a_heading_is_still_a_small_target() -> None:
    report = audit(screen(
        el(0, "Recent searches", clickable=False, bounds=(40, 400, 500, 480)),
        el(1, "Clear", bounds=(900, 400, 1040, 480))))               # 52 by 30 points, far away
    assert [f.index for f in report.findings if f.kind == "tight_target"] == [1]
