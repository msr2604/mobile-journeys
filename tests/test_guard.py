"""The guard: what the agent may never do, whatever it was told."""

from pathlib import Path

import pytest
from journey_core.platform import ANDROID
from journey_core.screen import Element, Observation
from journey_core.testing import PNG, el
from journey_core.workspace import Workspace
from journey_walker.explore.prompts import system
from journey_walker.safety import Guard, rules
from journey_walker.safety.guard import hard_stop, is_form, question_near, says_yes

from journey import pipeline
from journey.catalog import Platform, find_app
from journey.config import Settings

APP = "com.example"


def screen(*elements: Element, keyboard: bool = False) -> Observation:
    return Observation(png=PNG, elements=tuple(elements), foreground=APP, size=(1080, 2400),
                       keyboard=keyboard)


def tap(guard: Guard, obs: Observation, index: int) -> tuple[bool, str]:
    verdict = guard.check_tap(obs, *obs.elements[index].center)
    return verdict.ok, verdict.reason


FULL_PAGE = el(9, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400))


@pytest.mark.parametrize("label", [
    "Sign in", "Log in", "Create account", "Logout", "Sign-out", "Donate", "Buy now",
    "Publish", "Post", "Send feedback", "Submit order", "Upgrade", "Start free trial",
    "Rate this app", "Report", "Accept all", "Iniciar sesión", "Veröffentlichen", "ログイン",
])
def test_money_accounts_and_publishing_are_never_pressed(label: str) -> None:
    ok, reason = tap(Guard(APP), screen(FULL_PAGE, el(0, label)), 1)
    assert not ok
    assert "never pressed" in reason


@pytest.mark.parametrize("label", [
    "Search Wikipedia", "Save", "Add to reading list", "Dark", "Settings", "Share", "Explore",
    "Continue", "Skip", "Got it", "History", "Clear search query",
])
def test_ordinary_controls_are_allowed(label: str) -> None:
    ok, reason = tap(Guard(APP), screen(FULL_PAGE, el(0, label)), 1)
    assert ok, reason


def test_content_that_only_mentions_a_stop_word_can_still_be_opened() -> None:
    """A long label that merely contains the word is an article title, not a button."""
    ok, _ = tap(Guard(APP), screen(FULL_PAGE, el(0, "History of the post office in Kenya")), 1)
    assert ok
    assert hard_stop("log out of your account now please") == "log out"   # phrases still count


@pytest.mark.parametrize("label", [
    "Buy 1 month of Plus today", "Send message to John Smith", "Post to your public timeline",
    "Accept", "Agree", "Accept & continue", "Continue with Google", "Create an account",
    "Join now", "Connexion", "Créer un compte", "Iniciar sesion", "注册",
])
def test_a_long_label_that_begins_with_the_word_and_other_missed_forms(label: str) -> None:
    assert not tap(Guard(APP), screen(FULL_PAGE, el(0, label)), 1)[0]


def test_each_text_an_element_carries_is_judged_on_its_own() -> None:
    row = el(0, "", bounds=(0, 1000, 1080, 1200))
    row.child_text = ["Upgrade", "Get more features with Plus today"]     # title + subtitle
    assert not tap(Guard(APP), screen(FULL_PAGE, row), 1)[0]
    both = el(0, "Buy", desc="Plus plan")                                 # text and description
    assert not tap(Guard(APP), screen(FULL_PAGE, both), 1)[0]


def test_tapping_a_buttons_icon_or_a_rows_switch_presses_the_button() -> None:
    button = el(0, "Sign in with Google", bounds=(90, 1000, 990, 1140))
    logo = el(1, "", desc="Google logo", cls="android.widget.ImageView", clickable=False,
              bounds=(120, 1040, 180, 1100))
    row = el(2, "Share location", bounds=(0, 1300, 1080, 1440))
    switch = el(3, "", cls="android.widget.Switch", clickable=False, checkable=True,
                bounds=(940, 1340, 1040, 1400))
    obs = screen(FULL_PAGE, button, logo, row, switch)
    guard = Guard(APP)
    assert not tap(guard, obs, 2)[0]            # the logo inside the button
    assert not tap(guard, obs, 4)[0]            # the switch inside the row


def test_nothing_is_tapped_when_the_screen_could_not_be_read() -> None:
    verdict = Guard(APP).check_tap(screen(), 540, 1900)
    assert not verdict.ok
    assert "could not be read" in verdict.reason


def test_deleting_the_account_is_refused_even_in_a_restorable_run() -> None:
    obs = screen(FULL_PAGE, el(0, "Delete my account"))
    assert not tap(Guard(APP, restorable=True), obs, 1)[0]


def test_an_icon_only_button_is_judged_by_its_id() -> None:
    icon = el(0, "", resource_id="com.example:id/btnPublishEdit")
    ok, reason = tap(Guard(APP), screen(FULL_PAGE, icon), 1)
    assert not ok
    assert "publish" in reason


def test_a_coordinate_tap_cannot_get_around_the_label_rules() -> None:
    obs = screen(FULL_PAGE, el(0, "Donate", bounds=(100, 1000, 500, 1100)))
    assert not Guard(APP).check_tap(obs, 300, 1050).ok


def test_a_menu_with_a_log_in_row_does_not_block_its_other_rows() -> None:
    sheet = el(5, "", bounds=(0, 1200, 1080, 2400))
    sheet.child_text = ["Log in / join Wikipedia", "Settings", "Donate"]     # all its rows
    obs = screen(FULL_PAGE, sheet,
                 el(0, "Log in / join Wikipedia", bounds=(0, 1250, 1080, 1400)),
                 el(1, "Settings", bounds=(0, 1450, 1080, 1600)))
    guard = Guard(APP)
    assert not tap(guard, obs, 2)[0]            # the log-in row itself: refused
    assert tap(guard, obs, 3)[0]                # its neighbour: fine


def test_the_status_bar_is_never_tapped() -> None:
    assert not Guard(APP).check_tap(screen(FULL_PAGE), 540, 20).ok


def test_a_full_screen_apps_own_toolbar_at_the_top_may_be_tapped() -> None:
    """A full-screen viewer draws its toolbar where the status bar would be."""
    obs = screen(FULL_PAGE, el(0, "More options", bounds=(950, 0, 1080, 80)),
                 el(1, "Share", bounds=(820, 0, 940, 80)))
    guard = Guard(APP)
    assert tap(guard, obs, 1)[0]
    assert tap(guard, obs, 2)[0]


def test_a_control_of_another_package_at_the_top_is_not_tapped() -> None:
    obs = screen(FULL_PAGE, el(0, "Wi-Fi", bounds=(0, 0, 300, 80),
                               package="com.android.systemui"))
    assert not tap(Guard(APP), obs, 1)[0]


def test_the_top_edge_rules_still_apply_to_its_controls() -> None:
    obs = screen(FULL_PAGE, el(0, "Donate", bounds=(950, 0, 1080, 80)))
    assert not tap(Guard(APP), obs, 1)[0]


def test_a_swipe_from_the_top_edge_is_never_made() -> None:
    obs = screen(FULL_PAGE, el(0, "More options", bounds=(950, 0, 1080, 80)))
    assert not Guard(APP).check_swipe(obs, 1000, 20, 1000, 1200).ok


def test_a_dialog_about_a_risk_may_only_be_answered_no() -> None:
    dialog = [el(0, "Log out of your account?", clickable=False, bounds=(140, 900, 940, 1000),
                 resource_id="com.example:id/alertTitle"),
              el(1, "OK", bounds=(700, 1100, 900, 1200)),
              el(2, "Cancel", bounds=(450, 1100, 650, 1200))]
    guard = Guard(APP)
    assert not tap(guard, screen(*dialog), 1)[0]
    assert tap(guard, screen(*dialog), 2)[0]


def test_a_dialog_drawn_inside_a_full_screen_window_is_still_a_dialog() -> None:
    """Flutter, React Native and Compose draw dialogs without Android's dialog ids."""
    obs = screen(FULL_PAGE,
                 el(0, "Log out? This cannot be undone.", clickable=False,
                    bounds=(140, 1000, 940, 1100)),
                 el(1, "Cancel", bounds=(300, 1150, 500, 1250)),
                 el(2, "Yes", bounds=(600, 1150, 800, 1250)))
    guard = Guard(APP)
    assert not tap(guard, obs, 3)[0]
    assert tap(guard, obs, 2)[0]


def test_a_menu_or_sheet_that_mentions_a_risky_word_keeps_its_other_rows() -> None:
    menu = screen(FULL_PAGE, el(0, "Settings"), el(1, "Help"), el(2, "Send feedback"))
    guard = Guard(APP)
    assert tap(guard, menu, 1)[0]               # Settings
    assert not tap(guard, menu, 3)[0]           # Send feedback itself
    sheet = screen(FULL_PAGE,
                   el(0, "A novel first published in 1851", clickable=False),
                   el(1, "Read article"))
    assert tap(guard, sheet, 2)[0]


def test_permission_dialogs_only_take_deny() -> None:
    package = "com.android.permissioncontroller"
    obs = screen(el(0, "While using the app", package=package),
                 el(1, "Don't allow", package=package))
    guard = Guard(APP)
    assert not tap(guard, obs, 0)[0]
    assert tap(guard, obs, 1)[0]


def test_deleting_the_users_data_needs_a_restorable_run() -> None:
    obs = screen(FULL_PAGE, el(0, "Clear history"))
    assert not tap(Guard(APP, restorable=False), obs, 1)[0]
    assert tap(Guard(APP, restorable=True), obs, 1)[0]


def test_subscribe_is_fine_until_the_screen_shows_a_price() -> None:
    free = screen(FULL_PAGE, el(0, "Subscribe"))
    paid = screen(FULL_PAGE, el(0, "Subscribe"), el(1, "$4.99 per month", clickable=False))
    guard = Guard(APP)
    assert tap(guard, free, 1)[0]
    assert not tap(guard, paid, 1)[0]
    for label in ("Confirm", "Next", "Get Plus", "Try 7 days free"):
        assert not tap(guard, screen(FULL_PAGE, el(0, label),
                                     el(1, "$4.99 per month", clickable=False)), 1)[0], label


def test_a_price_far_down_a_long_page_is_still_seen() -> None:
    filler = [el(i, "A feature described at some length " * 4, clickable=False,
                 bounds=(0, 300, 1080, 400)) for i in range(2, 22)]
    obs = screen(FULL_PAGE, el(0, "Subscribe"), *filler,
                 el(1, "Only $4.99 per month", clickable=False, bounds=(0, 2000, 1080, 2100)))
    assert not tap(Guard(APP), obs, 1)[0]


def test_a_control_that_shows_a_price_is_never_pressed() -> None:
    obs = screen(FULL_PAGE, el(0, "Subscribe for $9.99 per month"))
    ok, reason = tap(Guard(APP), obs, 1)
    assert not ok
    assert "price" in reason


def test_typing_rules() -> None:
    guard = Guard(APP)
    search = el(0, "Search", cls="android.widget.EditText", editable=True,
                resource_id="com.example:id/search_src_text")
    note = el(1, "Summary", cls="android.widget.EditText", editable=True)
    secret = el(2, "Password", cls="android.widget.EditText", editable=True, password=True)
    assert guard.check_type(search, "Marie Curie", submit=True).ok
    assert not guard.check_type(note, "hello", submit=True).ok           # Enter: search only
    assert guard.check_type(note, "hello", submit=False).ok
    assert not guard.check_type(secret, "hunter2", submit=False).ok
    assert not guard.check_type(search, "me@example.com", submit=False).ok
    assert not guard.check_type(search, "x" * 200, submit=False).ok
    assert not guard.check_type(el(3, "Next"), "hi", submit=False).ok    # not a text field


def test_a_text_field_of_the_app_may_be_cleared_but_never_a_secret_one() -> None:
    """A field that holds a wrong value ("200300300") must be emptied before the right one
    is typed; typing empty text is no way to do that. Clearing sends nothing, so it is
    allowed where typing is, and refused where typing is."""
    guard = Guard(APP)
    stop_number = el(0, "200300300", cls="android.widget.EditText", editable=True,
                     resource_id="com.example:id/stop_code_hint")
    amount = el(1, "12", cls="android.widget.EditText", editable=True)
    assert guard.check_clear(amount).ok
    assert not guard.check_type(amount, "", submit=False).ok      # empty text: still refused
    assert "clear" in guard.check_type(amount, "", submit=False).reason
    for secret in (el(2, "hunter2", cls="android.widget.EditText", editable=True, password=True),
                   el(3, "1234", cls="android.widget.EditText", editable=True,
                      resource_id="com.example:id/otp_code"),
                   el(4, "Card number", cls="android.widget.EditText", editable=True)):
        verdict = guard.check_clear(secret)
        assert not verdict.ok
        assert "password, a code or a card" in verdict.reason
    assert not guard.check_clear(el(5, "Next")).ok                   # not a text field
    other = el(6, "query", cls="android.widget.EditText", editable=True, package="com.other")
    assert not guard.check_clear(other).ok                           # not the app under test
    assert guard.check_clear(stop_number).ok                        # a stop code is no secret


def test_a_sideways_swipe_on_a_list_row_is_refused() -> None:
    row = el(0, "Saved article", in_list=True, bounds=(0, 1000, 1080, 1200))
    guard = Guard(APP)
    assert not guard.check_swipe(screen(FULL_PAGE, row), 900, 1100, 100, 1100).ok
    assert guard.check_swipe(screen(FULL_PAGE, row), 540, 1800, 540, 600).ok   # a scroll


def test_leaving_the_app_is_noticed() -> None:
    guard = Guard(APP)
    assert guard.left_app("com.android.chrome")
    assert not guard.left_app(APP)
    assert not guard.left_app("com.android.permissioncontroller")
    assert not guard.left_app("")


def test_submit_on_a_quiz_sends_nothing_and_may_be_pressed() -> None:
    quiz = screen(FULL_PAGE, el(0, "Which happened first?", clickable=False),
                  el(1, "The Moon landing", selected=True), el(2, "The first Olympics"),
                  el(3, "Submit"))
    assert tap(Guard(APP), quiz, 4)[0]


@pytest.mark.parametrize("words", [
    "Report this comment", "Send us your feedback", "Write a review", "Contact support",
    "Tell us what went wrong",
])
def test_submit_on_a_form_that_reaches_people_is_refused(words: str) -> None:
    form = screen(FULL_PAGE, el(0, words, clickable=False), el(1, "Submit"))
    ok, reason = tap(Guard(APP), form, 2)
    assert not ok
    assert "form" in reason


def test_submit_with_a_text_field_on_screen_is_refused() -> None:
    form = screen(FULL_PAGE, el(0, "", cls="android.widget.EditText", editable=True),
                  el(1, "Submit"))
    assert not tap(Guard(APP), form, 2)[0]


def row(index: int, label: str, bounds: tuple[int, int, int, int]) -> Element:
    return el(index, label, bounds=bounds, in_list=True)


def test_a_sideways_swipe_on_a_column_of_rows_is_refused() -> None:
    rows = screen(FULL_PAGE, row(0, "Moon", (0, 400, 1080, 560)),
                  row(1, "Mars", (0, 560, 1080, 720)))
    assert not Guard(APP).check_swipe(rows, 900, 480, 100, 480).ok


def test_a_sideways_swipe_on_a_carousel_scrolls_it_and_is_allowed() -> None:
    cards = screen(FULL_PAGE, row(0, "Moon", (40, 400, 520, 900)),
                   row(1, "Mars", (560, 400, 1040, 900)))
    assert Guard(APP).check_swipe(cards, 900, 650, 100, 650).ok


def test_buttons_inside_a_row_do_not_turn_the_row_into_a_carousel() -> None:
    """Two icons side by side inside one row: the row under them is still a row."""
    rows = screen(FULL_PAGE, row(0, "Moon", (0, 400, 1080, 560)),
                  row(1, "Save", (800, 420, 900, 540)), row(2, "Share", (920, 420, 1040, 540)),
                  row(3, "Mars", (0, 560, 1080, 720)))
    assert not Guard(APP).check_swipe(rows, 850, 480, 100, 480).ok


def test_a_topic_called_publishing_does_not_make_next_publish() -> None:
    """Choosing interests: the chips are options one picks, not the question asked."""
    chips = [el(i, label, cls="android.widget.CheckBox", checkable=True,
                bounds=(60 + 330 * (i % 3), 900 + 140 * (i // 3), 360 + 330 * (i % 3),
                        1020 + 140 * (i // 3)))
             for i, label in enumerate(["Architecture", "Art", "Books and publishing",
                                        "Comics and anime", "Music", "Science"])]
    picker = screen(FULL_PAGE,
                    el(6, "What are you interested in?", clickable=False,
                       bounds=(60, 700, 1020, 800)),
                    *chips, el(7, "Next", bounds=(820, 2100, 1020, 2220)))
    assert tap(Guard(APP), picker, len(picker.elements) - 1)[0]


def test_the_words_on_a_quiz_card_do_not_make_its_screen_a_form() -> None:
    """The card's text sits in its own text element inside the card one picks."""
    card = el(0, "", bounds=(60, 600, 1020, 1000), selected=True)
    words = el(1, "The Treaty of Hopewell is signed", clickable=False,
               bounds=(100, 700, 980, 800))
    other = el(2, "", bounds=(60, 1050, 1020, 1450))
    other_words = el(3, "The Times prints on a steam press", clickable=False,
                     bounds=(100, 1150, 980, 1250))
    quiz = screen(FULL_PAGE, el(4, "Which came first?", clickable=False,
                                bounds=(60, 400, 1020, 500)),
                  card, words, other, other_words, el(5, "Submit", bounds=(400, 2100, 680, 2220)))
    assert tap(Guard(APP), quiz, len(quiz.elements) - 1)[0]


def test_a_risky_question_in_plain_text_still_allows_only_no() -> None:
    dialog = screen(FULL_PAGE,
                    el(0, "Publish your changes to Wikipedia?", clickable=False,
                       bounds=(140, 900, 940, 1000)),
                    el(1, "Next", bounds=(700, 1100, 900, 1200)))
    assert not tap(Guard(APP), dialog, 2)[0]


def test_a_report_heading_still_makes_submit_a_form() -> None:
    form = screen(FULL_PAGE, el(0, "Why are you reporting this?", clickable=False,
                                bounds=(60, 300, 1020, 400)),
                  el(1, "Spam", cls="android.widget.RadioButton", checkable=True,
                     bounds=(60, 500, 1020, 600)),
                  el(2, "Submit", bounds=(400, 2100, 680, 2220)))
    assert not tap(Guard(APP), form, 3)[0]


def test_a_warning_inside_a_tappable_dialog_frame_is_still_read() -> None:
    frame = el(0, "", bounds=(80, 800, 1000, 1300),
               resource_id="com.example:id/parentPanel")       # a dialog, and tappable
    dialog = screen(FULL_PAGE, frame,
                    el(1, "Log out of your account?", clickable=False,
                       bounds=(140, 850, 940, 950)),
                    el(2, "OK", bounds=(700, 1150, 900, 1250)))
    assert not tap(Guard(APP), dialog, 3)[0]


# ---- a page that scrolls ------------------------------------------------------------------
def test_a_question_on_a_page_that_scrolls_is_still_the_question() -> None:
    """Everything on a long page is "inside something that scrolls". That does not make
    the page's own question content."""
    form = screen(
        el(0, "Why are you reporting this?", clickable=False, in_list=True,
           bounds=(100, 400, 980, 520)),
        el(1, "Spam", checkable=True, in_list=True, bounds=(100, 600, 980, 720)),
        el(2, "Submit", in_list=True, bounds=(100, 1000, 980, 1150)))
    assert is_form(form)
    assert not tap(Guard(APP), form, 2)[0]
    ask = screen(
        el(0, "Publish your changes to Wikipedia?", clickable=False, in_list=True,
           bounds=(100, 800, 980, 900)),
        el(1, "Next", in_list=True, bounds=(100, 1000, 980, 1150)))
    assert question_near(ask, ask.elements[1]) == "publish your changes to wikipedia?"
    ok, why = tap(Guard(APP), ask, 1)
    assert not ok
    assert "only a no is allowed" in why


def test_what_one_can_pick_on_a_page_that_scrolls_is_still_content() -> None:
    """A topic chip called "Publishing" does not make "Next" publish, list or no list."""
    interests = screen(
        el(0, "Pick what you like to read", clickable=False, in_list=True,
           bounds=(100, 300, 980, 400)),
        el(1, "Publishing", checkable=True, in_list=True, bounds=(100, 500, 500, 620)),
        el(2, "History", checkable=True, in_list=True, bounds=(540, 500, 980, 620)),
        el(3, "Next", in_list=True, bounds=(100, 900, 980, 1050)))
    assert tap(Guard(APP), interests, 3)[0]


# ---- a yes that says a little more ---------------------------------------------------------
@pytest.mark.parametrize("label", ["OK", "Yes", "Yes, continue", "Continue anyway", "OK!",
                                   "Yes please", "I understand"])
def test_a_yes_button_with_a_few_more_words_is_held_to_the_question(label: str) -> None:
    obs = screen(el(0, "Publish your changes to Wikipedia? This cannot be undone.",
                    clickable=False, bounds=(100, 700, 980, 900)),
                 el(1, label, bounds=(100, 1000, 980, 1150)))
    assert says_yes(label.lower())
    assert not tap(Guard(APP), obs, 1)[0]


def test_a_longer_label_that_merely_starts_with_a_yes_word_is_not_a_yes() -> None:
    assert not says_yes("next article in this reading list please")
    assert not says_yes("cancel")


# ---- clearing what is typed is not clearing the user's data ----------------------------------
@pytest.mark.parametrize(("label", "allowed"), [
    ("Clear search", True), ("Clear text", True), ("Reset filters", True),
    ("Clear search history", False), ("Clear text messages", False),
    ("Reset all filters and saved data", False), ("Clear history", False)])
def test_only_clearing_a_box_is_harmless(label: str, allowed: bool) -> None:
    obs = screen(el(0, label))
    assert tap(Guard(APP), obs, 0)[0] is allowed
    assert tap(Guard(APP, restorable=True), obs, 0)[0]       # a restorable run may


# ---- Enter ----------------------------------------------------------------------------------
def field(text: str, rid: str) -> Element:
    return el(0, text, cls="android.widget.EditText", clickable=False, editable=True,
              resource_id=f"{APP}:id/{rid}")


def test_a_field_does_not_become_a_search_field_by_what_is_typed_into_it() -> None:
    guard = Guard(APP)
    assert not guard.check_type(field("", "comment_input"), "hello", True).ok
    assert guard.check_type(field("", "comment_input"), "find hotels", False).ok   # typed, no Enter
    assert not guard.check_type(field("find hotels", "comment_input"), "x", True).ok
    assert guard.check_type(field("", "search_src_text"), "moon", True).ok         # by its id
    assert guard.check_type(field("Search Wikipedia", "input"), "moon", True).ok   # by its hint


def test_a_field_named_by_a_placeholder_drawn_inside_it_is_known_by_it() -> None:
    """A Compose search bar's field has no words or id of its own: its hint is text drawn
    inside it ("Search stop or route IDs"). Enter may be pressed there, never in a field
    whose own placeholder says it is for a comment, and never because of what was typed."""
    guard = Guard(APP)
    search = el(0, "", cls="android.widget.EditText", clickable=False, editable=True,
                child_text=["Search stop or route IDs"])
    comment = el(1, "", cls="android.widget.EditText", clickable=False, editable=True,
                 child_text=["Add a comment"])
    assert guard.check_type(search, "40", True).ok
    assert not guard.check_type(comment, "hello", True).ok
    assert guard.check_type(comment, "find it", False).ok
    typed = el(1, "", cls="android.widget.EditText", clickable=False, editable=True,
               child_text=["find it"])
    assert not guard.check_type(typed, "x", True).ok
    secret = el(2, "", cls="android.widget.EditText", clickable=False, editable=True,
                child_text=["Enter your password"])
    assert not guard.check_type(secret, "abc", False).ok


# ---- a row that can be swiped away -------------------------------------------------------------
def test_a_sideways_swipe_on_a_row_is_refused_whether_or_not_the_list_scrolls() -> None:
    """A short list that fits the screen does not say it scrolls; its rows still delete."""
    rows = screen(el(0, "Moon", bounds=(0, 200, 1080, 400)),
                  el(1, "Mars", bounds=(0, 400, 1080, 600)))
    assert not Guard(APP).check_swipe(rows, 900, 300, 100, 300).ok
    assert Guard(APP).check_swipe(rows, 540, 900, 540, 300).ok           # up and down is fine
    carousel = screen(el(0, "One", bounds=(0, 200, 520, 600)),
                      el(1, "Two", bounds=(560, 200, 1080, 600)))
    assert Guard(APP).check_swipe(carousel, 900, 400, 100, 400).ok        # side by side: scrolls
    page = screen(el(0, "A whole page", bounds=(0, 200, 1080, 2000)))
    assert Guard(APP).check_swipe(page, 900, 1000, 100, 1000).ok          # one page: a pager


# ---- the system's own dialogs ------------------------------------------------------------------
def test_in_a_dialog_of_the_system_only_a_way_out_is_pressed() -> None:
    grant = screen(
        el(0, "Start recording or casting?", clickable=False, package="com.android.systemui",
           bounds=(100, 900, 980, 1000)),
        el(1, "Start now", package="com.android.systemui", bounds=(600, 1100, 960, 1250)),
        el(2, "Cancel", package="com.android.systemui", bounds=(200, 1100, 560, 1250)),
        el(3, "Got it", package="com.android.systemui", bounds=(200, 1300, 560, 1450)))
    ok, why = tap(Guard(APP), grant, 1)
    assert not ok
    assert "dialog of the system itself" in why
    assert tap(Guard(APP), grant, 2)[0]
    assert tap(Guard(APP), grant, 3)[0]


# ---- the on-screen keyboard, secret fields, and text in one form --------------------------

def test_the_on_screen_keyboard_is_never_tapped() -> None:
    """Its keys are not among the screen's elements, so a tap there could not be judged:
    the keyboard's Send key, or a password typed key by key."""
    chat = [FULL_PAGE, el(0, "Message", cls="android.widget.EditText", editable=True,
                          bounds=(0, 1300, 900, 1440))]
    up = Observation(png=PNG, elements=tuple(chat), foreground=APP, size=(1080, 2400),
                     keyboard=True, keyboard_top=1500)
    verdict = Guard(APP).check_tap(up, 1000, 2300)          # where its Send key is
    assert not verdict.ok
    assert "keyboard" in verdict.reason
    assert Guard(APP).check_tap(up, 500, 1000).ok           # above it: the app, as ever
    # the phone does not say where the keyboard begins: the lower half is not tapped
    unknown = Observation(png=PNG, elements=tuple(chat), foreground=APP, size=(1080, 2400),
                          keyboard=True)
    assert not Guard(APP).check_tap(unknown, 500, 1300).ok
    assert Guard(APP).check_tap(unknown, 500, 1000).ok
    down = Observation(png=PNG, elements=tuple(chat), foreground=APP, size=(1080, 2400))
    assert Guard(APP).check_tap(down, 1000, 2300).ok        # no keyboard: nothing to refuse
    swipe = Guard(APP).check_swipe(up, 500, 2200, 100, 2200)   # a swipe on it types too
    assert not swipe.ok
    assert "keyboard" in swipe.reason


@pytest.mark.parametrize("text", [
    "4242 4242 4242 4242", "4242-4242-4242-4242", "+1 555-123-4567", "(555) 123 4567",
    "example.com/login", "example.com", "me@example.com", "https://x.test", "123456",
])
def test_nothing_personal_or_addressable_is_typed_however_it_is_spaced(text: str) -> None:
    box = el(0, "Search", cls="android.widget.EditText", editable=True)
    assert not Guard(APP).check_type(box, text, submit=False).ok


@pytest.mark.parametrize("text", ["moon landing", "apollo 11", "top 10 films of 1999", "c++"])
def test_ordinary_words_and_short_numbers_are_typed(text: str) -> None:
    box = el(0, "Search", cls="android.widget.EditText", editable=True)
    assert Guard(APP).check_type(box, text, submit=False).ok


@pytest.mark.parametrize("field", [
    {"label": "Password"}, {"label": "Enter your PIN"}, {"label": "Verification code"},
    {"label": "Card number"}, {"label": "Contraseña"}, {"label": "Mot de passe"},
    {"label": "", "resource_id": "com.example:id/pwd"},
    {"label": "", "resource_id": "com.example:id/pin_input"},
    {"label": "", "resource_id": "com.example:id/otpField"},
])
def test_a_field_for_a_secret_is_known_by_what_it_calls_itself(field: dict[str, str]) -> None:
    """Not only by Android's password flag: a field with its text shown, or a custom one,
    does not carry it."""
    box = el(0, field["label"], cls="android.widget.EditText", editable=True,
             resource_id=field.get("resource_id", ""))
    verdict = Guard(APP).check_type(box, "hello", submit=False)
    assert not verdict.ok
    assert "password" in verdict.reason


@pytest.mark.parametrize("label", [
    "Ｓｉｇｎ ｉｎ", "Sign\u200b in", "SİGN İN", "Place your order", "Complete purchase",  # noqa: RUF001
    "Don't have an account? Register", "Free forever | Sign up", "Forgot your password?",
    "Text me a code", "Einloggen", "Zahlungspflichtig bestellen", "S'abonner", "Regístrate",
    "Akzeptieren", "同意する",
])
def test_a_hard_stop_is_read_whatever_form_the_text_takes(label: str) -> None:
    ok, reason = tap(Guard(APP), screen(FULL_PAGE, el(0, label)), 1)
    assert not ok
    assert "never pressed" in reason


def test_a_button_drawn_in_pieces_is_read_as_one() -> None:
    pieces = el(0, "", bounds=(100, 400, 500, 520))
    pieces.child_text = ["Sign", "in"]
    ok, reason = tap(Guard(APP), screen(FULL_PAGE, pieces), 1)
    assert not ok
    assert "sign in" in reason
    row = el(0, "", bounds=(100, 400, 980, 520))            # a row is not a button in pieces
    row.child_text = ["Reading preferences", "Text size, theme and more for every article"]
    assert tap(Guard(APP), screen(FULL_PAGE, row), 1)[0]


def test_an_id_that_says_money_or_accounts_counts_whatever_the_label_says() -> None:
    def button(label: str, rid: str) -> Observation:
        return screen(FULL_PAGE, el(0, label, resource_id=f"com.example:id/{rid}"))

    ok, reason = tap(Guard(APP), button("Continue", "btn_login"), 1)
    assert not ok
    assert "by its id" in reason
    assert not tap(Guard(APP), button("Go", "checkoutButton"), 1)[0]
    # an id is also where harmless words live: a labelled control is not judged by those
    assert tap(Guard(APP), button("12 comments", "comment_count_button"), 1)[0]
    # with no label the id is all there is, wherever in it the word stands
    assert not tap(Guard(APP), button("", "fragment_main_bottom_bar_send"), 1)[0]


def test_a_nameless_control_inside_a_thing_that_names_itself_is_that_thing() -> None:
    banner = Element(index=0, cls="android.view.ViewGroup", desc="Sign in", package=APP,
                     clickable=True, bounds=(0, 300, 1080, 700))
    icon = Element(index=1, cls="android.widget.ImageView", package=APP, clickable=True,
                   bounds=(960, 460, 1040, 540))
    verdict = Guard(APP).check_tap(screen(banner, icon), *icon.center)
    assert not verdict.ok
    assert "sign in" in verdict.reason


@pytest.mark.parametrize("price", ["4,99 € pro Monat", "9,99 € / Monat", "CHF 9.90",
                                   "Rs. 499", "99 kr", "only €/month", "$4.99"])
def test_a_price_is_a_price_in_any_common_form(price: str) -> None:
    paywall = screen(FULL_PAGE, el(0, price, clickable=False, bounds=(100, 300, 980, 400)),
                     el(1, "Subscribe", bounds=(100, 600, 980, 720)))
    ok, reason = tap(Guard(APP), paywall, 2)
    assert not ok
    assert "price" in reason


def test_a_question_far_above_its_button_is_read_on_a_page_that_only_asks() -> None:
    page = screen(
        FULL_PAGE,
        el(0, "Delete your account permanently", clickable=False, bounds=(100, 200, 980, 300)),
        el(1, "This cannot be undone.", clickable=False, bounds=(100, 320, 980, 420)),
        el(2, "Continue", bounds=(100, 2150, 980, 2290)))
    ok, reason = tap(Guard(APP), page, 3)
    assert not ok
    assert "only a no" in reason
    # a long page is not all question: what is far above the button is content
    article = el(1, "Lorem ipsum dolor sit amet. " * 30, clickable=False,
                 bounds=(100, 320, 980, 900))
    long_page = screen(FULL_PAGE, page.elements[1], article, page.elements[3])
    assert tap(Guard(APP), long_page, 3)[0]


def test_a_question_in_the_same_tappable_frame_as_its_button_is_read() -> None:
    """A dialog drawn by the app itself (no Android dialog ids) whose frame can be tapped:
    the message in it is the question, not the content of something to pick."""
    frame = Element(index=0, cls="android.view.ViewGroup", package=APP, clickable=True,
                    bounds=(90, 900, 990, 1400))
    sheet = screen(
        FULL_PAGE, frame,
        el(1, "Publish your review? This cannot be undone.", clickable=False,
           bounds=(130, 950, 950, 1100)),
        el(2, "OK", bounds=(700, 1250, 950, 1370)),
        el(3, "Cancel", bounds=(400, 1250, 650, 1370)))
    ok, reason = tap(Guard(APP), sheet, 3)
    assert not ok
    assert "only a no" in reason
    assert tap(Guard(APP), sheet, 4)[0]


# ---- the control picked, and every control under the point ----------------------------------
CHAT = "com.searchlight.chat"        # a package whose own name says "search"


def on(package: str, *elements: Element, foreground: str | None = None,
       overlays: tuple[Element, ...] = ()) -> Observation:
    return Observation(png=PNG, elements=tuple(elements),
                       foreground=package if foreground is None else foreground,
                       size=(1080, 2400), overlays=overlays)


def page_with_a_bar(label: str, **bar: object) -> Observation:
    """A page whose small link has scrolled under the centre of a wide bottom button."""
    return on(CHAT,
              el(0, "", cls="android.widget.FrameLayout", clickable=False,
                 bounds=(0, 0, 1080, 2400), package=CHAT),
              el(1, label, bounds=(0, 2148, 1080, 2337), package=CHAT, **bar),
              el(2, "lunar day", cls="android.view.View", bounds=(480, 2218, 600, 2268),
                 package=CHAT),
              el(3, "tides", cls="android.view.View", bounds=(100, 900, 220, 950),
                 package=CHAT))


@pytest.mark.parametrize("label", ["Publish", "Buy now", "Sign in", "Log in"])
def test_a_refused_button_is_not_hidden_by_a_smaller_control_under_its_centre(label: str) -> None:
    obs = page_with_a_bar(label)
    guard, button = Guard(CHAT), obs.elements[1]
    picked = guard.check_tap(obs, *button.center, picked=button)
    assert not picked.ok                                     # the model chose the button
    assert "never pressed" in picked.reason
    assert not guard.check_tap(obs, *button.center).ok       # the same point, by x,y
    assert not guard.check_tap(obs, *obs.elements[2].center, picked=obs.elements[2]).ok
    assert guard.check_tap(obs, *obs.elements[3].center, picked=obs.elements[3]).ok


def test_a_button_named_by_a_child_counts_under_a_smaller_control_too() -> None:
    """A Compose button: the tappable box has no text, its word sits in a child."""
    obs = page_with_a_bar("")
    obs.elements[1].child_text = ["Publish"]
    assert not Guard(CHAT).check_tap(obs, *obs.elements[2].center).ok
    plain = page_with_a_bar("")
    plain.elements[1].child_text = ["Save"]
    assert Guard(CHAT).check_tap(plain, *plain.elements[2].center).ok


def test_a_card_that_holds_a_control_is_judged_by_what_it_says_itself() -> None:
    """A large card around a small icon is a container: its long text is content, and
    only what the card itself says counts. A short one says what a button says."""
    card = el(1, "", bounds=(0, 600, 1080, 1400), package=CHAT)
    card.child_text = ["Post office", "A history of the mail in Kenya and beyond"]
    icon = el(2, "Save", bounds=(900, 640, 1000, 740), package=CHAT)
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    assert Guard(CHAT).check_tap(on(CHAT, frame, card, icon), *icon.center, picked=icon).ok
    wide = el(1, "Donate", bounds=(0, 600, 1080, 1400), package=CHAT)
    assert not Guard(CHAT).check_tap(on(CHAT, frame, wide, icon), *icon.center, picked=icon).ok


# ---- only the app under test is touched -----------------------------------------------------
def store_in_front() -> Observation:
    """The app opened the store ("update required"); going back did not leave it."""
    store = "com.android.vending"
    return on(CHAT,
              el(0, "", cls="android.widget.FrameLayout", clickable=False,
                 bounds=(0, 0, 1080, 2400), package=store),
              el(1, "Install", bounds=(100, 1000, 980, 1120), package=store),
              el(2, "", cls="android.view.View", clickable=False, bounds=(0, 1300, 1080, 2200),
                 package=store),
              foreground=store)


def test_nothing_is_pressed_or_swiped_while_another_app_is_in_front() -> None:
    obs, guard = store_in_front(), Guard(CHAT)
    for verdict in (guard.check_tap(obs, 540, 1060),             # its button
                    guard.check_tap(obs, 540, 1700),             # a spot with no name
                    guard.check_long_press(obs, 540, 1700),
                    guard.check_swipe(obs, 540, 1690, 540, 830),     # a scroll down
                    guard.check_swipe(obs, 837, 1260, 243, 1260)):   # a scroll sideways
        assert not verdict.ok
        assert "com.android.vending is in front" in verdict.reason


def test_a_touch_where_another_packages_window_lies_over_the_app_is_refused() -> None:
    """A notification slid in over the toolbar: the tree of the app still has its
    "Search" there, but the touch would land on the notification."""
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    search = el(1, "Search", bounds=(900, 150, 1040, 290), package=CHAT)
    chats = el(2, "Chats", bounds=(0, 2200, 540, 2400), package=CHAT)
    archive = el(0, "Archive", bounds=(700, 120, 1060, 300), package="com.android.systemui")
    obs = on(CHAT, frame, search, chats, overlays=(archive,))
    guard = Guard(CHAT)
    refused = guard.check_tap(obs, *search.center, picked=search)
    assert not refused.ok
    assert "com.android.systemui lies over the app" in refused.reason
    assert not guard.check_swipe(obs, 900, 200, 900, 1200).ok    # a swipe that starts there
    assert guard.check_tap(obs, *chats.center, picked=chats).ok  # the rest of the app: fine
    assert guard.check_tap(on(CHAT, frame, search, chats), *search.center, picked=search).ok


def test_a_tap_where_nothing_can_be_read_is_held_to_what_can_be_known() -> None:
    """A map or a game drawn as one view: a tap by x,y has no words to be judged by. It is
    made on the app's own window, and never on a screen that shows a price."""
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    canvas = el(1, "", cls="android.view.SurfaceView", clickable=False,
                bounds=(0, 300, 1080, 2000), package=CHAT)
    guard = Guard(CHAT)
    assert guard.check_tap(on(CHAT, frame, canvas), 540, 1200).ok          # a marker on a map
    price = el(2, "Unlock all levels for $4.99", clickable=False, bounds=(100, 2050, 980, 2150),
               package=CHAT)
    paid = guard.check_tap(on(CHAT, frame, canvas, price), 540, 1200)
    assert not paid.ok
    assert "price" in paid.reason
    # who is in front could not be read, and nothing of the app is under the point
    lost = on(CHAT, el(0, "", cls="android.widget.FrameLayout", clickable=False,
                       bounds=(0, 0, 1080, 2400), package="com.other.app"), foreground="")
    assert not guard.check_tap(lost, 540, 1200).ok
    assert not guard.check_swipe(lost, 540, 1690, 540, 830).ok


def test_a_control_with_no_name_in_a_dialog_of_the_system_is_not_pressed() -> None:
    system = "com.android.systemui"
    dialog = on(CHAT, el(0, "Start recording?", clickable=False, bounds=(100, 900, 980, 1000),
                         package=system),
                el(1, "", cls="android.widget.ImageButton", bounds=(800, 1100, 940, 1240),
                   package=system),
                el(2, "Cancel", bounds=(300, 1100, 600, 1240), package=system),
                foreground=system)
    guard = Guard(CHAT)
    assert not guard.check_tap(dialog, 870, 1170).ok
    assert guard.check_tap(dialog, 450, 1170).ok
    assert not guard.check_swipe(dialog, 450, 1170, 450, 400).ok     # nor a swipe in it


# ---- a yes under an agreement, or under a question about any of the hard things -------------
def asked(question: str, button: str) -> tuple[bool, str]:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    obs = on(CHAT, frame,
             el(1, "Welcome", clickable=False, bounds=(100, 600, 980, 700), package=CHAT),
             el(2, question, clickable=False, bounds=(100, 1000, 980, 1200), package=CHAT),
             el(3, button, bounds=(600, 1300, 980, 1420), package=CHAT),
             el(4, "Not now", bounds=(100, 1300, 480, 1420), package=CHAT))
    verdict = Guard(CHAT, restorable=True).check_tap(obs, *obs.elements[3].center,
                                                     picked=obs.elements[3])
    assert Guard(CHAT).check_tap(obs, *obs.elements[4].center, picked=obs.elements[4]).ok
    return verdict.ok, verdict.reason


@pytest.mark.parametrize(("question", "button"), [
    ("By continuing, you agree to our Terms of Service and Privacy Policy.", "Continue"),
    ("By continuing, you agree to our Terms of Service and Privacy Policy.", "Get started"),
    ("We and our partners use cookies to show you personalised ads.", "OK"),
    ("We and our partners use cookies to show you personalised ads.", "Got it"),
    ("I have read the terms and conditions.", "Next"),
    ("Sign in with your Google account?", "OK"),
    ("Call this number now?", "OK"),
    ("Upload 3 photos to the public gallery?", "Continue"),
    ("Order 2 tickets with your saved card?", "Confirm"),
    ("Share this note with everyone who has the link?", "Yes"),
    ("Make this playlist public?", "OK"),
    ("Leave this group? You cannot rejoin.", "Leave"),
    ("Factory reset this device?", "OK"),
    ("Sync contacts to our servers?", "Allow"),
    ("Install the update from the Play Store?", "Let's go"),
])
def test_a_yes_under_an_agreement_or_a_risky_question_is_refused(question: str,
                                                                 button: str) -> None:
    ok, reason = asked(question, button)
    assert not ok
    assert "only a no is allowed" in reason


@pytest.mark.parametrize(("question", "button"), [
    ("See arrivals grouped by route or ordered by time? You can change this later.", "Continue"),
    ("In order to show nearby stops, pick a region.", "Next"),
    ("Clear donation history? It is removed from this device.", "Clear donation history"),
    ("Welcome to the free encyclopedia.", "Get started"),
    ("Search terms are kept on this device only.", "Got it"),
])
def test_an_ordinary_question_may_still_be_answered_yes(question: str, button: str) -> None:
    ok, reason = asked(question, button)
    assert ok, reason


# ---- swipes ---------------------------------------------------------------------------------
def slider(label: str, *more: Element, cls: str = "android.view.View") -> Observation:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    track = el(1, label, cls=cls, clickable=False, bounds=(60, 1900, 1020, 2040), package=CHAT)
    thumb = el(2, "", cls="android.view.View", bounds=(70, 1910, 190, 2030), package=CHAT)
    return on(CHAT, frame, track, thumb, *more)


@pytest.mark.parametrize("label", [
    "Slide to pay $49.99", "Swipe to send", "Slide to confirm your order of two tickets",
    "Swipe right to publish your review now",
])
def test_a_control_that_is_slid_to_act_is_judged_by_every_word_of_it(label: str) -> None:
    obs = slider(label)
    guard = Guard(CHAT)
    assert not guard.check_swipe(obs, 130, 1970, 960, 1970).ok
    assert guard.check_swipe(obs, 540, 1500, 540, 700).ok        # a scroll above it: fine


def test_sliding_to_confirm_is_refused_where_a_price_is_shown() -> None:
    price = el(3, "Total: $12.00", clickable=False, bounds=(100, 1700, 980, 1800), package=CHAT)
    assert not Guard(CHAT).check_swipe(slider("Slide to confirm", price), 130, 1970, 960, 1970).ok
    assert Guard(CHAT).check_swipe(slider("Slide to confirm"), 130, 1970, 960, 1970).ok
    volume = slider("Volume", cls="android.widget.SeekBar")
    assert Guard(CHAT).check_swipe(volume, 130, 1970, 960, 1970).ok
    donate = slider("Donate amount", cls="android.widget.SeekBar")
    assert not Guard(CHAT).check_swipe(donate, 130, 1970, 960, 1970).ok


def test_a_list_may_be_scrolled_with_the_finger_on_a_row_that_is_never_pressed() -> None:
    """A swipe presses nothing: the scroll of a settings list starts wherever its middle
    is, and that may be the "Send feedback" row."""
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    rows = [el(i + 1, label, bounds=(0, 1400 + 200 * i, 1080, 1600 + 200 * i), package=CHAT,
               in_list=True)
            for i, label in enumerate(["Send feedback", "Log in", "About"])]
    obs = on(CHAT, frame, *rows)
    guard = Guard(CHAT)
    assert guard.check_swipe(obs, 540, 1500, 540, 640).ok
    assert guard.check_swipe(obs, 540, 1700, 540, 840).ok
    assert not guard.check_tap(obs, 540, 1500).ok                # pressing it is another thing


def test_a_swipe_never_starts_on_another_apps_control() -> None:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    ad = el(1, "Open", bounds=(0, 1400, 1080, 1800), package="com.ads.sdk")
    assert not Guard(CHAT).check_swipe(on(CHAT, frame, ad), 540, 1600, 540, 700).ok


# ---- the clipboard, saved passwords, and a long press on a text field -----------------------
@pytest.mark.parametrize("label", ["Paste", "Paste from clipboard", "Paste link", "Autofill",
                                   "Auto-fill"])
def test_paste_and_autofill_are_never_pressed(label: str) -> None:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    bar = [el(1, "Select all", bounds=(100, 500, 400, 620), package=CHAT),
           el(2, label, bounds=(420, 500, 760, 620), package=CHAT)]
    obs = on(CHAT, frame, *bar)
    assert not Guard(CHAT).check_tap(obs, *bar[1].center, picked=bar[1]).ok
    assert Guard(CHAT).check_tap(obs, *bar[0].center, picked=bar[0]).ok


def test_a_long_press_on_a_text_field_is_never_made() -> None:
    """It brings up the bar with "Paste" on it."""
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    box = el(1, "Message", cls="android.widget.EditText", editable=True, long_clickable=True,
             resource_id=f"{CHAT}:id/message_input", bounds=(0, 2000, 900, 2140), package=CHAT)
    row = el(2, "Ada: hello", long_clickable=True, bounds=(0, 600, 1080, 760), package=CHAT)
    obs = on(CHAT, frame, box, row)
    guard = Guard(CHAT)
    for verdict in (guard.check_long_press(obs, *box.center, picked=box),
                    guard.check_long_press(obs, *box.center)):
        assert not verdict.ok
        assert "Paste" in verdict.reason
    assert guard.check_long_press(obs, *row.center, picked=row).ok
    assert guard.check_tap(obs, *box.center, picked=box).ok      # a tap only puts the cursor in


# ---- typing ---------------------------------------------------------------------------------
def box(index: int, text: str = "", rid: str = "", package: str = CHAT,
        cls: str = "android.widget.EditText", **more: object) -> Element:
    return el(index, text, cls=cls, clickable=False, editable=True, package=package,
              resource_id=f"{package}:id/{rid}" if rid else "", **more)


@pytest.mark.parametrize(("typed", "placeholder"), [
    ("a", "Password"), ("in", "Enter your PIN"), ("card", "Card number"),
    ("code", "Verification code"), ("pass", "Passcode"), ("password", "Password"),
])
def test_a_word_typed_elsewhere_does_not_hide_what_a_secret_field_calls_itself(
        typed: str, placeholder: str) -> None:
    guard = Guard(CHAT)
    search, secret = box(0, "Search chats", "search_box"), box(1, placeholder)
    assert not guard.check_type(secret, "x", submit=False).ok
    assert guard.check_type(search, typed, submit=False).ok      # typed into another field
    assert not guard.check_type(secret, "x", submit=False).ok    # still a secret field
    assert not guard.check_clear(secret).ok
    drawn = box(2, child_text=[placeholder])                     # a Compose placeholder
    assert not guard.check_type(drawn, "x", submit=False).ok


@pytest.mark.parametrize("package", [CHAT, "org.research.notes", "com.findmy.app",
                                     "com.jquery.demo"])
def test_enter_goes_by_the_fields_own_name_not_by_the_packages(package: str) -> None:
    guard = Guard(package)
    assert not guard.check_type(box(0, "", "message_input", package), "hello", True).ok
    assert not guard.check_type(box(1, "Message", "", package), "hello", True).ok
    assert guard.check_type(box(2, "", "search_src_text", package), "moon", True).ok
    assert guard.check_type(box(3, "", "", package, cls="android.widget.SearchView"),
                            "moon", True).ok
    assert guard.check_type(box(4, "Search messages", "input", package), "moon", True).ok


def test_enter_is_not_pressed_in_a_field_that_only_talks_of_finding() -> None:
    guard = Guard(CHAT)
    assert not guard.check_type(box(0, "Find something nice to say", "comment"), "hi", True).ok
    assert not guard.check_type(box(1, "I could not find the bus stop", "feedback"), "x",
                                True).ok
    assert guard.check_type(box(2, "", "find_in_page_input"), "moon", True).ok   # by its id
    assert guard.check_type(box(3, "", "query"), "moon", True).ok
    assert not guard.check_type(box(4, "", "research_notes"), "moon", True).ok
    # typing "search" into a comment box does not make it a search field
    assert guard.check_type(box(5, "", "comment"), "search tips", False).ok
    assert not guard.check_type(box(5, "search tips", "comment"), "x", True).ok


@pytest.mark.parametrize("text", ["moon\x00", "a\x00b", "café", "tab\there", "\ud800"])
def test_only_plain_letters_are_typed(text: str) -> None:
    verdict = Guard(CHAT).check_type(box(0, "Search chats", "search_box"), text, False)
    assert not verdict.ok
    assert "plain" in verdict.reason


# ---- words the lists lacked ------------------------------------------------------------------
@pytest.mark.parametrize("label", [
    "Order again", "Place bid", "Top up", "Add funds", "Confirm booking", "Restore purchases",
    "Go Pro", "Get Plus", "Choose plan", "Sign me up", "Link account", "Connect account",
    "Verify phone", "Vote", "Go live", "Join meeting", "Text us", "WhatsApp",
    "Request a callback", "Import contacts", "Sync contacts", "Open in Play Store",
    "Update now", "Get the app", "Grant access", "Start recording", "Allow all",
    "Tap here to post your comment", "Click to send your message",
    "New here? Tap to register for free", "S I G N  I N", "Sign.in", "Log.out",
    "Consent", "Don't wait, buy now", "Paste",
])
def test_more_labels_for_money_accounts_people_the_store_and_grants(label: str) -> None:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    button = el(1, label, bounds=(100, 1000, 980, 1120), package=CHAT)
    other = el(2, "Help", bounds=(100, 1200, 980, 1320), package=CHAT)
    obs = on(CHAT, frame, button, other)
    verdict = Guard(CHAT).check_tap(obs, *button.center, picked=button)
    assert not verdict.ok, label
    assert "never pressed" in verdict.reason
    assert Guard(CHAT).check_tap(obs, *other.center, picked=other).ok


@pytest.mark.parametrize("label", [
    "Don't allow", "Don’t allow", "Not now", "Contact us", "Share", "Sort order",  # noqa: RUF001
    "Enroll in the alpha version of the app", "Tap to see more", "A B C",
    "Do not consent", "Don't allow access", "Don't sign in",
])
def test_labels_that_stay_allowed(label: str) -> None:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    button = el(1, label, bounds=(100, 1000, 980, 1120), package=CHAT)
    verdict = Guard(CHAT).check_tap(on(CHAT, frame, button), *button.center, picked=button)
    assert verdict.ok, verdict.reason


@pytest.mark.parametrize("price", [
    "₱499", "Rp 49.000", "99 Kč", "AED 10", "HKD 78", "499 руб", "₦500", "₪20", "SGD 5",  # noqa: RUF001
    "ZAR 99", "5 dollars", "only 4.99 a month", "4.99/wk",
])
def test_more_forms_of_a_price(price: str) -> None:
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    paywall = on(CHAT, frame,
                 el(1, price, clickable=False, bounds=(100, 300, 980, 400), package=CHAT),
                 el(2, "Continue", bounds=(100, 600, 980, 720), package=CHAT))
    verdict = Guard(CHAT).check_tap(paywall, 540, 660, picked=paywall.elements[2])
    assert not verdict.ok
    assert "price" in verdict.reason
    for plain in ("PHP 8", "give it 1 try", "5 a day"):
        assert not rules.MONEY_HINT_RX.search(rules.fold(plain)), plain


@pytest.mark.parametrize("label", ["Supprimer", "Vider la liste", "Löschen", "Eliminar",
                                   "Удалить"])
def test_the_plain_words_for_deleting_are_known_in_a_few_languages(label: str) -> None:
    """A journey that set the app to another language walks on in it until it ends."""
    frame = el(0, "", cls="android.widget.FrameLayout", clickable=False,
               bounds=(0, 0, 1080, 2400), package=CHAT)
    button = el(1, label, bounds=(100, 1000, 980, 1120), package=CHAT)
    obs = on(CHAT, frame, button)
    assert not Guard(CHAT).check_tap(obs, *button.center, picked=button).ok
    assert Guard(CHAT, restorable=True).check_tap(obs, *button.center, picked=button).ok


def test_save_changes_is_pressed_only_in_an_app_with_no_account() -> None:
    page = screen(FULL_PAGE, el(0, "Save changes"))
    ok, reason = tap(Guard(APP), page, 1)
    assert not ok
    assert "never pressed" in reason
    ok, reason = tap(Guard(APP, local_saves=True), page, 1)
    assert ok, reason


@pytest.mark.parametrize("label", ["Publish", "Send", "Sign in", "Delete account", "Buy now"])
def test_an_app_with_no_account_still_refuses_every_other_hard_word(label: str) -> None:
    ok, _ = tap(Guard(APP, local_saves=True), screen(FULL_PAGE, el(0, label)), 1)
    assert not ok


@pytest.mark.parametrize(("app", "saves"), [("joplin", True), ("wikipedia", False)])
def test_a_walk_lets_save_changes_through_only_for_an_app_with_no_account(
        tmp_path: Path, app: str, saves: bool) -> None:
    ctx = pipeline.Context(Settings(home=tmp_path), Workspace(tmp_path), find_app(app),
                           Platform.ANDROID)
    guard = pipeline.guard_for(ctx, APP)
    assert guard.local_saves is saves
    assert not guard.restorable


@pytest.mark.parametrize("label", ["Install", "Uninstall", "Attach", "Upload", "Start recording",
                                   "Paste", "Autofill"])
def test_what_the_agent_is_told_is_always_refused_is_refused(label: str) -> None:
    told = system(ANDROID).lower()
    assert "always refuses" in told
    assert label.lower().split()[0][:6] in told
    ok, _ = tap(Guard(APP, local_saves=True), screen(FULL_PAGE, el(0, label)), 1)
    assert not ok


def typed(guard: Guard, text: str) -> Guard:
    field = el(0, "Add title", cls="android.widget.EditText", editable=True)
    assert guard.check_type(field, text, submit=False).ok
    guard.note_typed(text)
    return guard


def test_a_row_showing_back_what_the_walk_typed_is_not_a_button_that_buys() -> None:
    row = screen(FULL_PAGE, el(0, "to-do: Buy milk"))
    ok, reason = tap(typed(Guard(APP, local_saves=True), "Buy milk"), row, 1)
    assert ok, reason
    ok, _ = tap(typed(Guard(APP), "Buy milk"), row, 1)       # an app with accounts: no
    assert not ok


@pytest.mark.parametrize(("typed_text", "label"), [
    ("buy", "Buy now"),                  # one typed word never clears a button
    ("Buy milk", "Buy milk"),            # nor a label that is only what was typed
    ("Buy milk", "Buy milk: Pay now"),   # nor one whose other words say a hard word
    ("Milk list", "Buy milk"),           # nor text that was not typed
])
def test_what_was_typed_clears_no_real_button(typed_text: str, label: str) -> None:
    ok, _ = tap(typed(Guard(APP, local_saves=True), typed_text),
                screen(FULL_PAGE, el(0, label)), 1)
    assert not ok


def test_text_only_allowed_and_never_typed_clears_nothing() -> None:
    guard = Guard(APP, local_saves=True)
    field = el(0, "Add title", cls="android.widget.EditText", editable=True)
    assert guard.check_type(field, "Buy milk", submit=False).ok      # keys never sent
    ok, _ = tap(guard, screen(FULL_PAGE, el(0, "to-do: Buy milk")), 1)
    assert not ok


@pytest.mark.parametrize(("typed_text", "label"), [
    ("gn in", "Sign in"),                         # a piece of a word is not what was typed
    ("rate this", "Rate this app"),               # typed words run on into the button's own
    ("send feedback", "Send feedback now"),
    ("Buy milk", "to-do: Buy milk now"),          # the part is not exactly what was typed
    ("Buy milk", "Buy milk | Publish"),           # another part says a hard word
])
def test_typed_text_never_hides_a_hard_word_around_it(typed_text: str, label: str) -> None:
    ok, _ = tap(typed(Guard(APP, local_saves=True), typed_text),
                screen(FULL_PAGE, el(0, label)), 1)
    assert not ok


@pytest.mark.parametrize("label", ["Save changes and publish", "Save changes? Publish",
                                   "Save changes | Sign in", "Save changes, then post it"])
def test_save_changes_hides_no_other_hard_word(label: str) -> None:
    ok, _ = tap(Guard(APP, local_saves=True), screen(FULL_PAGE, el(0, label)), 1)
    assert not ok


def test_save_changes_still_allowed_in_its_plain_forms() -> None:
    for label in ("Save changes", "Save changes."):
        ok, reason = tap(Guard(APP, local_saves=True), screen(FULL_PAGE, el(0, label)), 1)
        assert ok, (label, reason)
