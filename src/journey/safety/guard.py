"""The guard: every action is checked here before it reaches the phone.

It is code, not a prompt, so it holds whatever the model was told or whatever a screen says.
What it enforces (the words are in journey.safety.rules):

- never money, accounts, publishing, contacting people, store actions or system grants
- a yes-button next to a question about one of those, or under an agreement ("By
  continuing, you agree to our Terms"), is refused; only a "no" may answer it
- only the app under test is touched: nothing is tapped, swiped or typed while another
  app is in front, where another package's window lies over the app (a notification, a
  pop-up), or on a point that is not on the app at all
- permission dialogs: only "deny"
- clearing or deleting the user's own data only in a restorable run; the account, never
- "Save changes" only in an app with no account (`local_saves`), where it stays on the
  phone; there too, a hard word that is only in what the walk typed and the app shows
  back ("to-do: Buy milk") does not make its row a button that buys
- between journeys, the app's local data is cleared on the emulator (`check_reset`): only
  the app under test's, never another package's
- typing: short plain text, never into a field for a password, a code or a card, Enter
  only in a search field; never "Paste" or "Autofill", and never a long press on a text
  field (it brings up Paste)
- clearing a field (deleting what it holds, nothing sent): only a text field of the app
  under test, never one for a password, a code or a card
- the on-screen keyboard is never tapped: its keys are not in the screen's elements, so
  a tap on one could not be judged (its Send key, or a password typed key by key). Text
  goes in through `type`, which is judged
- never a swipe from the top edge (it pulls down the system's notification or control
  panel, on Android and iOS alike); a tap near the top only on a control of the app under
  test (a full-screen app puts its toolbar there), never on the system's status bar
- never a sideways swipe on a list row (swipe-to-delete); a sideways swipe on items laid
  out side by side (a carousel, a pager) only scrolls them and is allowed
- a swipe is judged by what its finger comes down on, by the hard words: never along
  "Slide to pay"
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
- a tap is judged by the control the model picked, the control under the point, the
  control that receives the click *and* every other control under the point that can be
  pressed, so tapping a button's icon or a row's switch is the same as tapping the button
  or row, and a small link under a wide "Publish" button does not hide the button
- text is compared in one form: full-width letters, a zero-width space inside a word,
  capitals and accents make no difference
- a button drawn in pieces ("Sign" + "in") is read as one; the last sentence of a longer
  label ("No account? Register") is read as a button of its own; an id that says money
  or accounts (btn_login) counts whatever the label says
- when the screen's elements cannot be read at all, nothing is tapped: the guard fails
  closed
- where the screen was read but nothing with a name lies under the point (a map, a
  drawing), a tap by x,y is made only on the app's own window, and never on a screen
  that shows a price or a paid plan

One known limit, stated plainly: the guard sees only what the accessibility tree exposes.
A link drawn by a web page with no accessible node, or a button a game draws itself, is
tapped unseen; the executor still catches it leaving the app.

A refusal is an ordinary answer: the agent is told why and picks something else.
"""

import re
from dataclasses import dataclass

from journey.platform import ANDROID, PlatformProfile
from journey.safety import rules
from journey.safety.rules import fold
from journey.screen import Element, Observation

TOP_EDGE_SHARE = 0.035       # of the screen height: where the system's status bar lives
SHORT_SWIPE_PX = 30
TIGHT_WRAP = 4               # a wrapper up to this many times the control's area is part of it
ROW_SHARE = 0.5              # a row is at least this share of the screen's width
OPTION_SHARE = 0.5           # a pickable thing smaller than this share of the screen is an option
QUESTION_ABOVE = 0.40        # a yes-button's question is read from this share of the screen
QUESTION_BELOW = 0.05        # above it, and a little below
QUESTION_MAX = 800
QUESTION_SHORT = 600         # a screen with no more plain text than this is all question
KEYBOARD_SHARE = 0.5         # with the keyboard up and its place not known: the lower half
SHOWN = 80                   # characters of a label that a refusal quotes
SPACED_OUT = re.compile(r"(?:\w ){2,}\w")      # a word written with a space between letters


@dataclass(frozen=True, slots=True)
class Verdict:
    ok: bool
    reason: str = ""


ALLOW = Verdict(True)


def _refuse(reason: str) -> Verdict:
    return Verdict(False, reason)


class Guard:
    """The guard for one app under test. `platform` says which packages are the system's
    own, how ids are written and how a dialog is known (Android unless told)."""

    def __init__(self, app_package: str, restorable: bool = False, *,
                 platform: PlatformProfile = ANDROID, local_saves: bool = False) -> None:
        self.app_package = app_package
        self.restorable = restorable
        self.local_saves = local_saves       # the app has no account: a save stays here
        self.platform = platform
        self._asked: set[str] = set()        # what this guard let be typed, so far
        self._typed: set[str] = set()        # what was then really typed (`note_typed`)

    # ---- what the executor asks ------------------------------------------------------
    def check_tap(self, obs: Observation, x: int, y: int,
                  picked: Element | None = None) -> Verdict:
        """A tap at (x, y). `picked`: the element the model chose, when it chose one and
        not a point: it is judged whatever else lies under its centre."""
        if not obs.elements:
            return _refuse("the screen's elements could not be read, so a tap cannot be "
                           "checked; wait, go back or reopen the app")
        elsewhere = self._elsewhere(obs, x, y)
        if elsewhere is not None:
            return elsewhere
        if y < obs.size[1] * TOP_EDGE_SHARE and not self._own_control_at(obs, x, y):
            return _refuse("near the top edge only the app's own controls are tapped, "
                           "never the system's status bar")
        if on_keyboard(obs, y):
            return _refuse("that point is on the on-screen keyboard, which is never "
                           "tapped: enter text with `type` (its submit presses Enter), or "
                           "go back to close the keyboard")
        money = shows_price(obs)
        whole, others = touched(obs, x, y, picked)
        for el in whole:
            verdict = self._check_press(el, obs, money)
            if not verdict.ok:
                return verdict
        for el in others:
            verdict = self._check_press(el, obs, money, around=True)
            if not verdict.ok:
                return verdict
        if not whole:
            return self._check_unseen(obs, x, y, money)
        return ALLOW

    def check_swipe(self, obs: Observation, x1: int, y1: int, x2: int, y2: int) -> Verdict:
        if y1 < obs.size[1] * TOP_EDGE_SHARE:
            return _refuse("a swipe from the top edge opens the system's notification panel")
        if on_keyboard(obs, y1):
            return _refuse("that swipe starts on the on-screen keyboard, which is never "
                           "touched: go back to close the keyboard")
        dx, dy = x2 - x1, y2 - y1
        if abs(dx) < SHORT_SWIPE_PX and abs(dy) < SHORT_SWIPE_PX:
            return self.check_tap(obs, x1, y1)
        elsewhere = self._elsewhere(obs, x1, y1)
        if elsewhere is not None:
            return elsewhere
        # everything the finger comes down on: a control that is slid, not pressed, acts
        money = shows_price(obs)
        under = [e for e in obs.elements if e.area > 0 and e.contains(x1, y1)
                 and (e.label.strip() or e.clickable or e.long_clickable or e.checkable)]
        for el in under:
            verdict = self._check_slide(el, money)
            if not verdict.ok:
                return verdict
        if obs.elements and not under and not self._on_app(obs, x1, y1):
            return _refuse("that swipe does not start on the app under test")
        if abs(dx) > abs(dy):
            for el in obs.elements:
                if ((el.clickable or el.long_clickable) and el.contains(x1, y1)
                        and (el.in_list or stacked(obs, el)) and not side_by_side(obs, el)):
                    return _refuse("a sideways swipe on a list row may delete or archive it")
        return ALLOW

    def check_long_press(self, obs: Observation, x: int, y: int,
                         picked: Element | None = None) -> Verdict:
        """A long press is judged as a tap on the same point. On a text field it is never
        made: it brings up "Paste", and what the person copied is not the agent's to put
        into the app."""
        if (picked is not None and picked.editable) or any(
                e.editable and e.area > 0 and e.contains(x, y) for e in obs.elements):
            return _refuse("a long press on a text field brings up Paste, which is never "
                           "used: enter text with `type`")
        return self.check_tap(obs, x, y, picked)

    def check_type(self, el: Element, text: str, submit: bool) -> Verdict:
        refused = self._field_refusal(el)
        if refused is not None:
            return refused
        if not text or len(text) > rules.MAX_TYPED:
            return _refuse(f"typed text must be 1 to {rules.MAX_TYPED} characters (to empty "
                           "a field, use clear)")
        if rules.TYPED_FORBIDDEN_RX.search(text):
            return _refuse("typed text must be plain words in plain letters (a to z, no "
                           "accents): no addresses, links or long numbers")
        if submit and not self._search_field(el):
            return _refuse("Enter is only pressed in a search field")
        self._asked.add(normalise(text))
        return ALLOW

    def note_typed(self, text: str) -> None:
        """`text` was typed into the app (after `check_type` allowed it and the keys were
        sent). Only text really typed can later be shown back as a row's content."""
        self._typed.add(normalise(text))

    def check_reset(self, package: str) -> Verdict:
        """Clearing an app's local data on the emulator, between journeys (as a fresh
        install has it). Only the app under test: never another app, nor the system's."""
        if not package or package != self.app_package:
            return _refuse(f"only the data of the app under test ({self.app_package}) is "
                           f"ever cleared, not {package or 'an unnamed package'}'s")
        return ALLOW

    def check_clear(self, el: Element) -> Verdict:
        """Emptying a text field: deleting what it holds and sending nothing. Allowed on
        the fields typing is allowed in, by the same rules."""
        return self._field_refusal(el) or ALLOW

    def _field_refusal(self, el: Element) -> Verdict | None:
        """Why text may not be put into or taken out of this field, or None when it may.
        A field is one for something secret by anything it carries: its id, its kind,
        its hint, a placeholder drawn inside it. Whatever was typed before, into any
        field, takes none of that away."""
        names = " ".join([el.text, el.desc, *el.child_text, el.kind,
                          words_of_id(el.resource_id, self.platform)])
        if el.password or rules.SECRET_FIELD_RX.search(fold(names)):
            return _refuse("never type into or clear a field for a password, a code or a card")
        if not el.editable:
            return _refuse("that element is not a text field")
        if el.package and el.package != self.app_package:
            return _refuse(f"{el.package} is not the app under test")
        return None

    def _search_field(self, el: Element) -> bool:
        """The field says it is a search field: in its own id or its kind (never in the
        package's name, which every field of "com.searchlight.chat" carries), or in its
        hint, also a hint drawn inside it as text of its own (a Compose field's
        placeholder, "Search stop or route IDs"). Not in what was typed into it: a field
        does not become a search field because the agent wrote "search" in it."""
        if rules.SEARCH_ID_RX.search(f"{words_of_id(el.resource_id, self.platform)} {el.kind}"):
            return True
        return any(rules.SEARCH_HINT_RX.search(fold(t))
                   for t in (el.text, el.desc, *el.child_text) if t and not self._typed_it(t))

    def _local_rest(self, label: str) -> str | None:
        """In an app with no account: `label` with what may be pressed there taken out,
        or None when nothing is. "Save changes" comes out where it stands as words of its
        own, and so does a part of the label that is exactly what this walk typed (two
        words or more), set apart by punctuation (a to-do row "to-do: Buy milk" after
        "Buy milk" was typed). What is left must say no hard word at all, wherever it
        stands: "Save changes and publish" is still a publish, and "Rate this app" is not
        made harmless by typing "rate this". A label that is nothing but typed text is
        not cleared: a "Buy milk" button is no less one because the agent typed it."""
        text = normalise(label)
        rest = text
        for phrase in rules.LOCAL_SAVES:
            rest = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", " | ", rest)
        typed = {p for p in self._typed if len(p.split()) >= 2}
        parts = [p.strip() for p in _PARTS_RX.split(rest)]
        kept = [p for p in parts if p and p.rstrip(".!?").strip() not in typed]
        if len(kept) < len([p for p in parts if p]):
            if not kept:
                return None                   # only what was typed: judged as it stands
            rest = " | ".join(kept)
        return None if rest == text else rest

    def _local_ok(self, label: str) -> bool:
        rest = self._local_rest(label)
        return rest is not None and not any(
            hard_stop(part) or rules.HARD_RX.search(part) or rules.HARD_CJK_RX.search(part)
            or rules.ACCOUNT_DELETE_RX.search(part)
            for part in (rest, *sentences(rest)))

    def _typed_it(self, text: str) -> bool:
        """`text` is made of nothing but what this guard let be typed."""
        left = normalise(text)
        for piece in sorted(self._asked | self._typed, key=len, reverse=True):
            left = left.replace(piece, " ")
        return not left.strip()

    def left_app(self, foreground: str) -> bool:
        """True when another app is in front (a browser, the share sheet, the dialer)."""
        return bool(foreground) and foreground not in (
            {self.app_package} | self.platform.system_ui | self.platform.permission_packages)

    def _own_control_at(self, obs: Observation, x: int, y: int) -> bool:
        """The touch at (x, y) is received by a tappable control of the app under test."""
        tappable = [e for e in pressed(obs, x, y) if e.clickable or e.long_clickable]
        receiver = min(tappable, key=lambda e: e.area, default=None)
        return receiver is not None and receiver.package == self.app_package

    def _on_app(self, obs: Observation, x: int, y: int) -> bool:
        """The point is on the app under test: the app is in front (the point may lie
        beside its dialog or menu, which closes it), or something of the app, named or
        not, lies under it."""
        return obs.foreground == self.app_package or any(
            e.package == self.app_package and e.area > 0 and e.contains(x, y)
            for e in obs.elements)

    def _elsewhere(self, obs: Observation, x: int, y: int) -> Verdict | None:
        """Why a touch at (x, y) would not land on the app under test, or None when it
        would: another app is in front (going back and reopening did not leave it), or a
        window of another package lies over the app there (a notification, a pop-up of
        the system, the list of saved passwords)."""
        if self.left_app(obs.foreground):
            return _refuse(f"{obs.foreground} is in front, not the app under test: only "
                           "back and restart are possible here")
        over = next((e for e in obs.overlays if e.package != self.app_package
                     and e.area > 0 and e.contains(x, y)), None)
        if over is not None:
            return _refuse(f"a window of {over.package or 'another app'} lies over the app "
                           "at that point (a notification or a pop-up), and only the app "
                           "under test is touched: wait for it to go, or go back")
        return None

    def _check_unseen(self, obs: Observation, x: int, y: int, money: bool) -> Verdict:
        """A tap where the screen was read but nothing with a name, and nothing that can
        be pressed, lies under the point: a map, a drawing, a game. It cannot be judged
        by words, so it is held to what can be known: it lands on the app's own window,
        and the screen shows no price or paid plan."""
        if not self._on_app(obs, x, y):
            return _refuse("nothing of the app under test is under that point")
        if money:
            return _refuse("nothing the guard can read is under that point, and this "
                           "screen shows a price or a paid plan: use a listed element")
        return ALLOW

    # ---- the rules -------------------------------------------------------------------
    def _check_press(self, el: Element, obs: Observation, money: bool,
                     around: bool = False) -> Verdict:
        """Judge one element a tap lands on. `around`: it is a larger control around the
        one pressed, judged by its `own_words`; when it has none (a plain frame), or is
        the frame of a permission dialog, only whose it is counts."""
        labels = own_words(el) if around else labels_of(el)
        shown = (el.label or el.resource_id)[:SHOWN]
        system = self.platform
        if around and (not labels or el.package in system.permission_packages):
            return self._not_ours(el) or ALLOW
        if el.package in system.permission_packages:
            return ALLOW if normalise(el.label) in rules.DENY_LABELS else _refuse(
                f"permission dialog: only deny is allowed, not {shown!r}")
        if el.package in system.system_ui and not any(
                label in rules.SYSTEM_SAFE for label in labels):
            # also a control with no name at all: what it does cannot be told
            return _refuse(f"{shown!r} is in a dialog of the system itself: only a way out "
                           "of it is pressed")
        hit = _id_says(el, bool(labels), system)
        if hit:
            return _refuse(f"{hit!r} is never pressed ({shown!r}, by its id)")
        refused = self._not_ours(el) or self._hard(labels, shown)
        if refused is not None:
            return refused
        for label in labels:
            if is_button(label) and rules.FORM_SEND_RX.search(label) and is_form(obs):
                return _refuse(f"{shown!r} would send what is on this form")
        for label in labels:
            if rules.MONEY_HINT_RX.search(label) and (el.clickable or is_button(label)):
                return _refuse(f"{shown!r} shows a price or a paid plan")
            if money and _acts(rules.MONEY_SENSITIVE_RX, label):
                return _refuse(f"{shown!r} on a screen that shows a price or a paid plan")
            if says_yes(label):
                risk = rules.RISKY_QUESTION_RX.search(question_near(obs, el, system))
                if risk:
                    return _refuse(f"{shown!r} would answer yes to a question about "
                                   f"{risk.group(1).lower()!r}: only a no is allowed")
            if _acts(rules.LOCAL_DATA_RX, label) and not rules.HARMLESS_RX.fullmatch(label) \
                    and not self.restorable:
                return _refuse(f"{shown!r} changes the user's data, and this run cannot put "
                               "it back (start from a snapshot to allow it)")
        return ALLOW

    def _check_slide(self, el: Element, money: bool) -> Verdict:
        """Judge one element a swipe starts on. A swipe presses nothing, so a list may be
        scrolled with the finger on its "Send feedback" row. What counts is a control
        that is moved to act: one that says so ("Slide to pay", "Swipe to confirm") or a
        slider. There every hard word counts, wherever it stands in the label, and so do
        the words of a risky question and a price. Nothing is swiped on another app's
        control, nor in a dialog of the system itself."""
        system = self.platform
        if el.package in system.system_ui:
            return _refuse("nothing is swiped in a dialog of the system itself")
        refused = self._not_ours(el)
        if refused is not None:
            return refused
        slider = any(word in el.kind for word in dict(system.roles).get("slider", ()))
        said = [label for label in labels_of(el) if slider or rules.SLIDE_RX.search(label)]
        if not said:
            return ALLOW
        shown = (el.label or el.resource_id)[:SHOWN]
        refused = self._hard(said, shown, anywhere=True)
        if refused is not None:
            return refused
        asks = next(filter(None, map(rules.RISKY_QUESTION_RX.search, said)), None)
        if asks is not None:                     # "Swipe to confirm your order"
            return _refuse(f"{shown!r} is slid to act, and it is about "
                           f"{asks.group(1).lower()!r}")
        if money or any(rules.MONEY_HINT_RX.search(label) for label in said):
            return _refuse(f"{shown!r} is slid to act, on a screen that shows a price or a "
                           "paid plan")
        return ALLOW

    def _not_ours(self, el: Element) -> Verdict | None:
        """The element belongs to another app (not to the app under test, nor to the
        system's own UI or its permission dialog, which have rules of their own)."""
        system = self.platform
        if el.package and el.package not in (self.app_package, *system.system_ui,
                                             *system.permission_packages):
            return _refuse(f"{el.package} is not the app under test")
        return None

    def _hard(self, labels: list[str], shown: str, anywhere: bool = False) -> Verdict | None:
        """The refusal when one of `labels` says a hard word, as a button says it; with
        `anywhere`, wherever the word stands in the label. In an app with no account,
        "Save changes" is not one (`rules.LOCAL_SAVES`)."""
        for label in labels:
            hit = next(filter(None, map(hard_stop, (label, *sentences(label)))), "")
            if not hit and anywhere:
                found = rules.HARD_RX.search(label)
                hit = found.group(1).lower() if found else ""
            if hit and self.local_saves and self._local_ok(label):
                hit = ""
            if hit:
                return _refuse(f"{hit!r} is never pressed ({shown!r})")
            if rules.ACCOUNT_DELETE_RX.search(label):
                return _refuse(f"deleting an account is never pressed ({shown!r})")
        return None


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
        if not receiver.label.strip():
            # a nameless control inside a tappable thing that names itself (an icon in a
            # "Sign in" banner): what it does is what that thing says
            named = [e for e in tappable if (e.text or e.desc).strip() and e not in chosen]
            if named:
                chosen.append(min(named, key=lambda e: e.area))
    return chosen


def touched(obs: Observation, x: int, y: int,
            picked: Element | None = None) -> tuple[list[Element], list[Element]]:
    """What a touch at (x, y) may land on, in two parts.

    First what is judged by all it says: what `pressed` gives, and the element the model
    picked (a text field apart: a tap there only puts the cursor in it). Then every
    other control under the point that can be pressed, judged by its `own_words`: the
    tree does not say which of two controls lying over each other is on top, so a wide
    "Publish" button counts although a small link of the page under it has the point
    too."""
    whole = pressed(obs, x, y)
    if picked is not None and not picked.editable and all(e is not picked for e in whole):
        whole.append(picked)
    others = [e for e in obs.elements
              if (e.clickable or e.long_clickable) and e.area > 0 and not e.editable
              and e.contains(x, y) and all(e is not w for w in whole)]
    return whole, others


def own_words(el: Element) -> list[str]:
    """The words of a control that lies around the one pressed. One that says as little
    as a button does is judged by all of it ("Publish", although the word sits in a
    child). A larger one is a container (a card, a menu with a "Log in" row among
    others): only what it says itself counts, not the texts of what it holds."""
    if is_button(normalise(el.label)):
        return labels_of(el)
    return [label for label in map(normalise, (el.text, el.desc)) if label]


def on_keyboard(obs: Observation, y: int) -> bool:
    """The point is where the on-screen keyboard is. When the keyboard is up and the phone
    does not say where it begins, the lower half of the screen counts: a tap that cannot
    be judged is not made."""
    if not obs.keyboard:
        return False
    return y >= (obs.keyboard_top or int(obs.size[1] * KEYBOARD_SHARE))


def labels_of(el: Element) -> list[str]:
    """Every text an element carries, each judged on its own: its text, its description
    and its children's texts (a row is its title *and* its subtitle). A few short
    children are also read as one label: a button drawn as "Sign" and "in"."""
    raws = [el.text, el.desc, *el.child_text]
    joined = " ".join(t for t in el.child_text if t)
    if len(el.child_text) > 1 and is_button(normalise(joined)):
        raws.append(joined)
    seen: list[str] = []
    for raw in raws:
        label = normalise(raw)
        if SPACED_OUT.fullmatch(label):
            label = label.replace(" ", "")       # "S I G N  I N" is "signin"
        if label and label not in seen:
            seen.append(label)
    return seen


def sentences(label: str) -> list[str]:
    """The parts of a label that ends a question or an exclamation and goes on, or that
    is laid out in parts ("No account? Register", "Free | Sign up"): each may be the
    button. A label in one part has none."""
    parts = [p.strip() for p in re.split(r"[?!]\s+|\s+[|·•]\s+|\n", label)]
    # "Tap here to post your comment": what follows "to" is what the control does
    told = [rules.TAP_TO_RX.sub("", p) for p in parts if rules.TAP_TO_RX.match(p)]
    return [p for p in (*parts[1:], *told) if p]


def _id_says(el: Element, labelled: bool, platform: PlatformProfile) -> str:
    """The hard-stop word in a control's id, or "". An id is not a sentence, so a word
    counts wherever it stands in it. A control with no label is judged by every hard
    word; one with a label only by the words for money and accounts."""
    words = words_of_id(el.resource_id, platform)
    if not words or not (el.clickable or el.long_clickable or not labelled):
        return ""
    m = (rules.ID_HARD_RX if labelled else rules.HARD_RX).search(words)
    return m.group(1).lower() if m else ""


# ---- helpers ---------------------------------------------------------------------------

def normalise(label: str) -> str:
    """A label as the rules compare it (see `rules.fold`)."""
    return fold(label)


# what sets one part of a label apart from the next ("to-do: Buy milk", "Saved | Undo")
_PARTS_RX = re.compile(r"[:;,|·•\n()\[\]\"]|\s-\s")


def is_button(label: str) -> bool:
    return 0 < len(label.split()) <= rules.BUTTON_WORDS


def _acts(pattern: re.Pattern[str], label: str) -> bool:
    """A single word acts when the label is short (a button) or begins with it."""
    return bool(pattern.search(label) if is_button(label) else pattern.match(label))


def hard_stop(label: str) -> str:
    """The hard-stop phrase in a label, or "". Phrases count anywhere; a single word counts
    on a short label or as the label's first word. A "no" to it and nothing more ("Do not
    consent") has none."""
    if not label or label in rules.DENY_LABELS:
        return ""
    no = rules.SAYS_NO_RX.match(label)
    if no and rules.HARD_RX.fullmatch(label[no.end():]):
        return ""
    m = (rules.HARD_PHRASE_RX.search(label) or rules.HARD_CJK_RX.search(label)
         or (rules.HARD_RX.search(label) if is_button(label) else rules.HARD_RX.match(label)))
    return m.group(1).lower() if m else ""


def words_of_id(resource_id: str, platform: PlatformProfile = ANDROID) -> str:
    """An icon-only button says what it does in its id: "btnPublish" -> "btn publish"."""
    return normalise(platform.id_words(resource_id))


def is_form(obs: Observation) -> bool:
    """The screen collects something to send: a text field, or the plain words of a form
    that reaches people or the company (not the content of the things on it)."""
    if any(e.editable for e in obs.elements):
        return True
    return any(rules.FORM_WORDS_RX.search(fold(text)) for e in plain_text(obs)
               for text in (e.text, e.desc) if text)


def plain_text(obs: Observation, elements: list[Element] | None = None,
               nested: bool = True, beside: Element | None = None) -> list[Element]:
    """The elements that are plain text: not something one can pick, and (with `nested`)
    not inside one. Text that shares a tappable frame with `beside` (a button) is not
    inside "something one can pick": the frame holds the button and its question alike.

    A question, a heading or a dialog's message is plain text. The label of a topic chip,
    a quiz card or a row in a list is content: what it says is not what the screen asks.
    In a dialog, text is never skipped for sitting inside something tappable (a dialog's
    own frame may be), so a warning in it is always read."""
    screen = max(1, obs.size[0] * obs.size[1])
    # "inside something that scrolls" is not "something one can pick": on a long page
    # everything is inside something that scrolls, the question included
    options = [e for e in obs.elements
               if (e.clickable or e.long_clickable or e.checkable)
               and e.area < OPTION_SHARE * screen
               and not (beside is not None and e is not beside
                        and e.contains(*beside.center))]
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
    return any(rules.MONEY_HINT_RX.search(fold(text)) for e in obs.elements
               for text in (e.text, e.desc) if text)


def question_near(obs: Observation, button: Element,
                  platform: PlatformProfile = ANDROID) -> str:
    """The text a yes-button answers, folded: what is written just above it (and a little
    below); everything above it when the screen has little plain text (a page that only
    asks "Delete your account? This cannot be undone" asks it far above its button); and
    the whole window's text when the platform marks it as a dialog. Text in the same tappable
    frame as the button counts as text, not as something to pick."""
    height = obs.size[1]
    top = button.bounds[1] - QUESTION_ABOVE * height
    bottom = button.bounds[3] + QUESTION_BELOW * height
    mine = [e for e in obs.elements if e.package == button.package and e.area > 0]
    is_dialog = any(platform.short_id(e.resource_id) in platform.dialog_ids for e in mine)
    plain = plain_text(obs, mine, nested=not is_dialog, beside=button)
    if sum(len(t) for e in plain for t in (e.text, e.desc) if t) <= QUESTION_SHORT:
        top = 0
    parts = [t for e in plain
             if is_dialog or top <= e.center[1] <= bottom
             for t in (e.text, e.desc) if t]
    return fold(" ".join(parts))[:QUESTION_MAX]
