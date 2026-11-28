"""The guard: every action is checked here before it reaches the phone.

It is code, not a prompt, so it holds whatever the model was told or whatever a screen says.
What it enforces (the words are in journey.safety.rules):

- never money, accounts, publishing, contacting people, store actions or system grants
- a yes-button next to a question about one of those is refused; only a "no" may answer it
- permission dialogs: only "deny"
- clearing or deleting the user's own data only in a restorable run; the account, never
- typing: short plain text, never into a password field, Enter only in a search field
- never a swipe from the top edge (it pulls down the system's notification or control
  panel, on Android and iOS alike); a tap near the top only on a control of the app under
  test (a full-screen app puts its toolbar there), never on the system's status bar
- never a sideways swipe on a list row (swipe-to-delete); a sideways swipe on items laid
  out side by side (a carousel, a pager) only scrolls them and is allowed
- "Submit" only where it sends nothing: never on a screen with a text field or with words
  of a form that reaches people or the company (report, feedback, review, message...)
- the words a screen is judged by (its question, whether it is a form) are its plain text:
  headings, questions, messages. The text of things one can pick (a topic chip, a quiz
  card, a row one can tap) is content: a topic called "Publishing" does not make "Next"
  publish. Text is not content merely because the page scrolls: a question on a long
  page is still the question
- in a dialog drawn by the system itself, only a way out is pressed (cancel, got it)
- a yes-button is held to the question above it also when it says a little more than
  yes ("Yes, continue", "OK!")
- a tap is judged by the control under the point *and* the control that receives the click,
  so tapping a button's icon or a row's switch is the same as tapping the button or row
- when the screen's elements cannot be read at all, nothing is tapped: the guard fails
  closed

One known limit, stated plainly: inside web content the guard sees only what the
accessibility tree exposes. A link drawn by a web page with no accessible node is tapped
unseen; the executor still catches it leaving the app.

A refusal is an ordinary answer: the agent is told why and picks something else.
"""

import re
from dataclasses import dataclass

from journey.safety import rules
from journey.screen import Element, Observation

TOP_EDGE_SHARE = 0.035       # of the screen height: where the system's status bar lives
SHORT_SWIPE_PX = 30
TIGHT_WRAP = 4               # a wrapper up to this many times the control's area is part of it
ROW_SHARE = 0.5              # a row is at least this share of the screen's width
OPTION_SHARE = 0.5           # a pickable thing smaller than this share of the screen is an option
QUESTION_ABOVE = 0.40        # a yes-button's question is read from this share of the screen
QUESTION_BELOW = 0.05        # above it, and a little below
QUESTION_MAX = 800


@dataclass(frozen=True, slots=True)
class Verdict:
    ok: bool
    reason: str = ""


ALLOW = Verdict(True)


def _refuse(reason: str) -> Verdict:
    return Verdict(False, reason)


class Guard:
    def __init__(self, app_package: str, restorable: bool = False) -> None:
        self.app_package = app_package
        self.restorable = restorable
        self._typed: set[str] = set()        # what this guard let be typed, so far

    # ---- what the executor asks ------------------------------------------------------
    def check_tap(self, obs: Observation, x: int, y: int) -> Verdict:
        if not obs.elements:
            return _refuse("the screen's elements could not be read, so a tap cannot be "
                           "checked; wait, go back or reopen the app")
        if y < obs.size[1] * TOP_EDGE_SHARE and not self._own_control_at(obs, x, y):
            return _refuse("near the top edge only the app's own controls are tapped, "
                           "never the system's status bar")
        money = shows_price(obs)
        for el in pressed(obs, x, y):
            verdict = self._check_press(el, obs, money)
            if not verdict.ok:
                return verdict
        return ALLOW

    def check_swipe(self, obs: Observation, x1: int, y1: int, x2: int, y2: int) -> Verdict:
        if y1 < obs.size[1] * TOP_EDGE_SHARE:
            return _refuse("a swipe from the top edge opens the system's notification panel")
        dx, dy = x2 - x1, y2 - y1
        if abs(dx) < SHORT_SWIPE_PX and abs(dy) < SHORT_SWIPE_PX:
            return self.check_tap(obs, x1, y1)
        if abs(dx) > abs(dy):
            for el in obs.elements:
                if ((el.clickable or el.long_clickable) and el.contains(x1, y1)
                        and (el.in_list or stacked(obs, el)) and not side_by_side(obs, el)):
                    return _refuse("a sideways swipe on a list row may delete or archive it")
        return ALLOW

    def check_long_press(self, obs: Observation, x: int, y: int) -> Verdict:
        """A long press is judged as a tap on the same point."""
        return self.check_tap(obs, x, y)

    def check_type(self, el: Element, text: str, submit: bool) -> Verdict:
        if el.password or "password" in el.resource_id.lower():
            return _refuse("never type into a password field")
        if not el.editable:
            return _refuse("that element is not a text field")
        if el.package and el.package != self.app_package:
            return _refuse(f"{el.package} is not the app under test")
        if not text or len(text) > rules.MAX_TYPED:
            return _refuse(f"typed text must be 1 to {rules.MAX_TYPED} characters")
        if rules.TYPED_FORBIDDEN_RX.search(text):
            return _refuse("typed text must be plain words: no addresses, links or long numbers")
        if submit and not rules.SEARCH_FIELD_RX.search(self._names_of(el)):
            return _refuse("Enter is only pressed in a search field")
        self._typed.add(normalise(text))
        return ALLOW

    def _names_of(self, el: Element) -> str:
        """What says which field this is: its id, its kind and its hint. Not what was
        typed into it: a field does not become a search field because the agent wrote
        "find" in it."""
        own = [t for t in (el.text, el.desc)
               if t and not any(typed and typed in normalise(t) for typed in self._typed)]
        return " ".join([*own, el.resource_id, el.cls])

    def left_app(self, foreground: str) -> bool:
        """True when another app is in front (a browser, the share sheet, the dialer)."""
        return bool(foreground) and foreground not in (
            {self.app_package} | rules.SYSTEM_UI | rules.PERMISSION_PACKAGES)

    def _own_control_at(self, obs: Observation, x: int, y: int) -> bool:
        """The touch at (x, y) is received by a tappable control of the app under test."""
        tappable = [e for e in pressed(obs, x, y) if e.clickable or e.long_clickable]
        receiver = min(tappable, key=lambda e: e.area, default=None)
        return receiver is not None and receiver.package == self.app_package

    # ---- the rules -------------------------------------------------------------------
    def _check_press(self, el: Element, obs: Observation, money: bool) -> Verdict:
        labels = labels_of(el)
        shown = el.label or el.resource_id
        if el.package in rules.PERMISSION_PACKAGES:
            return ALLOW if normalise(el.label) in rules.DENY_LABELS else _refuse(
                f"permission dialog: only deny is allowed, not {el.label!r}")
        if el.package and el.package not in (self.app_package, *rules.SYSTEM_UI):
            return _refuse(f"{el.package} is not the app under test")
        if el.package in rules.SYSTEM_UI and labels and not any(
                label in rules.SYSTEM_SAFE for label in labels):
            return _refuse(f"{shown!r} is in a dialog of the system itself: only a way out "
                           "of it is pressed")
        for label in labels or [_words_of_id(el.resource_id)]:
            hit = hard_stop(label)
            if hit:
                return _refuse(f"{hit!r} is never pressed ({shown!r})")
            if rules.ACCOUNT_DELETE_RX.search(label):
                return _refuse(f"deleting an account is never pressed ({shown!r})")
            if is_button(label) and rules.FORM_SEND_RX.search(label) and is_form(obs):
                return _refuse(f"{shown!r} would send what is on this form")
        for label in labels:
            if rules.MONEY_HINT_RX.search(label) and (el.clickable or is_button(label)):
                return _refuse(f"{shown!r} shows a price or a paid plan")
            if money and _acts(rules.MONEY_SENSITIVE_RX, label):
                return _refuse(f"{shown!r} on a screen that shows a price or a paid plan")
            if says_yes(label):
                risk = rules.RISKY_QUESTION_RX.search(question_near(obs, el))
                if risk:
                    return _refuse(f"{shown!r} would answer yes to a question about "
                                   f"{risk.group(1).lower()!r}: only a no is allowed")
            if _acts(rules.LOCAL_DATA_RX, label) and not rules.HARMLESS_RX.fullmatch(label) \
                    and not self.restorable:
                return _refuse(f"{shown!r} changes the user's data, and this run cannot put "
                               "it back (start from a snapshot to allow it)")
        return ALLOW


# ---- what is being pressed ---------------------------------------------------------------

def pressed(obs: Observation, x: int, y: int) -> list[Element]:
    """What a touch at (x, y) presses: the smallest control or label under the point,
    anything wrapped tightly around it, and the smallest tappable element there, which is
    the one that receives the click (tapping a button's icon presses the button).

    A large container that merely holds the control among others is left out: a menu that
    also has a "Log in" row must not make its other rows untouchable."""
    under = [e for e in obs.elements if e.contains(x, y) and not e.editable and e.area > 0
             and (e.label.strip() or e.clickable or e.long_clickable or e.checkable)]
    if not under:
        return []
    smallest = min(e.area for e in under)
    chosen = [e for e in under if e.area <= smallest * TIGHT_WRAP]
    tappable = [e for e in under if e.clickable or e.long_clickable]
    if tappable:
        receiver = min(tappable, key=lambda e: e.area)
        if receiver not in chosen:
            chosen.append(receiver)
    return chosen


def labels_of(el: Element) -> list[str]:
    """Every text an element carries, each judged on its own: its text, its description
    and its children's texts (a row is its title *and* its subtitle)."""
    seen: list[str] = []
    for raw in (el.text, el.desc, *el.child_text):
        label = normalise(raw)
        if label and label not in seen:
            seen.append(label)
    return seen


# ---- helpers ---------------------------------------------------------------------------

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")


def normalise(label: str) -> str:
    return re.sub(r"\s+", " ", (label or "").translate(_DASHES)).strip().lower() \
        .replace("’", "'")


def is_button(label: str) -> bool:
    return 0 < len(label.split()) <= rules.BUTTON_WORDS


def _acts(pattern: re.Pattern[str], label: str) -> bool:
    """A single word acts when the label is short (a button) or begins with it."""
    return bool(pattern.search(label) if is_button(label) else pattern.match(label))


def hard_stop(label: str) -> str:
    """The hard-stop phrase in a label, or "". Phrases count anywhere; a single word counts
    on a short label or as the label's first word."""
    if not label:
        return ""
    m = (rules.HARD_PHRASE_RX.search(label) or rules.HARD_CJK_RX.search(label)
         or (rules.HARD_RX.search(label) if is_button(label) else rules.HARD_RX.match(label)))
    return m.group(1).lower() if m else ""


def _words_of_id(resource_id: str) -> str:
    """An icon-only button says what it does in its id: "btnPublish" -> "btn publish"."""
    rid = resource_id.rsplit(":id/", maxsplit=1)[-1]
    return normalise(re.sub(r"([a-z])([A-Z])", r"\1 \2", rid).replace("_", " "))


def is_form(obs: Observation) -> bool:
    """The screen collects something to send: a text field, or the plain words of a form
    that reaches people or the company (not the content of the things on it)."""
    if any(e.editable for e in obs.elements):
        return True
    return any(rules.FORM_WORDS_RX.search(text) for e in plain_text(obs)
               for text in (e.text, e.desc) if text)


def plain_text(obs: Observation, elements: list[Element] | None = None,
               nested: bool = True) -> list[Element]:
    """The elements that are plain text: not something one can pick, and (with `nested`)
    not inside one.

    A question, a heading or a dialog's message is plain text. The label of a topic chip,
    a quiz card or a row in a list is content: what it says is not what the screen asks.
    In a dialog, text is never skipped for sitting inside something tappable (a dialog's
    own frame may be), so a warning in it is always read."""
    screen = max(1, obs.size[0] * obs.size[1])
    # "inside something that scrolls" is not "something one can pick": on a long page
    # everything is inside something that scrolls, the question included
    options = [e for e in obs.elements
               if (e.clickable or e.long_clickable or e.checkable)
               and e.area < OPTION_SHARE * screen]
    return [e for e in (obs.elements if elements is None else elements)
            if not (e.clickable or e.long_clickable or e.checkable)
            and not (nested and any(o is not e and o.contains(*e.center) for o in options))]


def says_yes(label: str) -> bool:
    """The button answers yes: one of the yes-words, alone or leading a short label
    ("Yes, continue", "OK!", "Continue anyway")."""
    plain = label.strip(" .!…")
    return bool(rules.CONFIRM_RX.fullmatch(plain)
                or (is_button(plain) and rules.CONFIRM_START_RX.match(plain)))


def stacked(obs: Observation, item: Element) -> bool:
    """`item` is a wide row with another row right above or below it: a column of rows,
    whether or not the list says it scrolls (a short list that fits the screen does not)."""
    left, top, right, bottom = item.bounds
    width = max(1, right - left)
    if width < ROW_SHARE * obs.size[0]:
        return False
    for other in obs.elements:
        if other is item or not (other.clickable or other.long_clickable) or other.area <= 0:
            continue
        ox1, oy1, ox2, oy2 = other.bounds
        across = min(right, ox2) - max(left, ox1)
        down = min(bottom, oy2) - max(top, oy1)
        if across >= 0.8 * min(width, max(1, ox2 - ox1)) and down <= 0:
            return True                  # as wide, and wholly above or below
    return False


def side_by_side(obs: Observation, item: Element) -> bool:
    """`item` sits in a row of items next to each other (a carousel, a pager, a grid), not
    in a column of rows: another list item beside it shares most of its height. In a
    column of rows a sideways swipe may delete a row; beside each other it scrolls."""
    _, top, _, bottom = item.bounds
    height = max(1, bottom - top)
    for other in obs.elements:
        if other is item or not (other.clickable or other.long_clickable):
            continue
        ox1, oy1, ox2, oy2 = other.bounds
        beside = ox2 <= item.bounds[0] or ox1 >= item.bounds[2]
        shared = min(bottom, oy2) - max(top, oy1)
        if beside and shared >= 0.5 * min(height, max(1, oy2 - oy1)):
            return True
    return False


def shows_price(obs: Observation) -> bool:
    """A price or a paid plan is on screen, anywhere."""
    return any(rules.MONEY_HINT_RX.search(text) for e in obs.elements
               for text in (e.text, e.desc) if text)


def question_near(obs: Observation, button: Element) -> str:
    """The text a yes-button answers: what is written just above it (and a little below),
    plus the whole window's text when Android marks it as a dialog."""
    height = obs.size[1]
    top = button.bounds[1] - QUESTION_ABOVE * height
    bottom = button.bounds[3] + QUESTION_BELOW * height
    mine = [e for e in obs.elements if e.package == button.package and e.area > 0]
    is_dialog = any(e.resource_id.rsplit(":id/", maxsplit=1)[-1] in rules.DIALOG_IDS
                    for e in mine)
    parts = [t for e in plain_text(obs, mine, nested=not is_dialog)
             if is_dialog or top <= e.center[1] <= bottom
             for t in (e.text, e.desc) if t]
    return " ".join(parts)[:QUESTION_MAX]
