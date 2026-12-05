"""What a screen reader would say on a screen, item by item, in the order it moves through.

A blind person using TalkBack or VoiceOver does not see the screen: they swipe from one
item to the next and hear each one read out: its name, what kind of thing it is, and its
state ("Dark, radio button, checked"). This module turns a screen's elements into that
list. It is code, not a model, and the same for Android and iOS: it goes by what each
element says about itself, not by how the screen looks. What a platform calls each kind
of control (its widget classes) comes from its profile (journey.platform), and so do the
habits of its UI toolkits (Jetpack Compose's outer box, below).

Simplifications, stated plainly: the order is the order of the elements as the system
lists them (which is how both screen readers move by default), and custom accessibility
actions, headings and live regions are not modelled. Measured against TalkBack on 20
recorded screens (tests/data/talkback), it makes 249 of TalkBack's 250 stops, in order;
the screen reader's README says what it does not model.
"""

from dataclasses import asdict, dataclass
from typing import Any

from journey.platform import ANDROID, PlatformProfile
from journey.screen import Element

UNLABELED = "unlabeled"


@dataclass(frozen=True, slots=True)
class Announcement:
    """One stop of the screen reader."""

    index: int               # the element's index on the screen
    label: str               # its name, "" when it has none
    role: str                # "button", "edit box", ... or "" for plain text
    state: str               # "checked", "not checked", "selected", "disabled", or ""
    actionable: bool         # it can be activated (double-tap) or typed into

    @property
    def text(self) -> str:
        """What is read out."""
        parts = [self.label or UNLABELED, self.role, self.state]
        return ", ".join(p for p in parts if p)

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "text": self.text}


def role_of(element: Element, platform: PlatformProfile = ANDROID) -> str:
    """What kind of control the screen reader says it is, by the words of its class
    (the platform's widget classes): a word counts when it ends the class's name, or is
    followed by one of the platform's tails ("SwitchCompat" is a switch)."""
    kind = element.kind
    if element.editable or any(word in kind for word in platform.edit_kinds):
        return "edit box"
    for role, words in platform.roles:
        if any(kind.endswith(word + tail) for word in words for tail in platform.kind_tails):
            # a picture that can be pressed is announced as a button
            return "button" if role == "image" and _pressable(element) else role
    return "button" if _pressable(element) else ""


def announce(elements: tuple[Element, ...] | list[Element],
             platform: PlatformProfile = ANDROID) -> list[Announcement]:
    """The screen reader's stops on a screen, in order."""
    stops = [e for e in elements if e.area > 0 and _is_stop(e, platform)]
    pressable = [e for e in stops if _pressable(e)]
    # a switch or checkbox that cannot be pressed itself, inside a row that can: the screen
    # reader reads them as one item, "Show images, switch, checked"
    inner = {}
    for e in stops:
        if e.checkable and not _pressable(e):
            around = [p for p in pressable if p is not e and p.contains(*e.center)]
            if around:
                inner[min(around, key=lambda p: p.area).index] = e
    merged = {id(e) for e in inner.values()}
    # the items that take the screen reader's focus themselves; a nameless frame around
    # other items (a scrim, a card's outer box, a list) is not one of them
    items = {e.index for e in stops if _takes_focus(e, platform) and id(e) not in merged
             and not (_pressable(e) and not e.label.strip() and not e.editable
                      and _wraps_stops(e, stops, platform))}
    out = []
    for e in stops:
        if id(e) in merged:
            continue
        if not _takes_focus(e, platform):
            if e.owner in items or _already_read(e, stops):
                continue             # its text is read as part of the item around it
        elif e.index not in items:
            continue
        part = inner.get(e.index)
        out.append(Announcement(index=e.index, label=" ".join(e.label.split()),
                                role=role_of(part or e, platform),
                                state=_state(part) if part else _state(e),
                                actionable=_actionable(e)))
    return out


def stop_for(index: int, elements: tuple[Element, ...] | list[Element],
             stops: list[Announcement]) -> Announcement | None:
    """The stop a screen-reader user would land on to act on element `index`: that element
    itself, or the smallest control around it."""
    by_index = {s.index: s for s in stops}
    if index in by_index:
        return by_index[index]
    target = next((e for e in elements if e.index == index), None)
    if target is None:
        return None
    around = [e for e in elements if e.index in by_index and by_index[e.index].actionable
              and e.contains(*target.center)]
    return by_index[min(around, key=lambda e: e.area).index] if around else None


def row_of(stop: Announcement, elements: tuple[Element, ...] | list[Element],
           stops: list[Announcement]) -> Announcement | None:
    """The named row around a switch or a checkbox that has no name of its own (a settings
    row: "Show link previews" with a switch at its end). The row is read out with its
    name and pressing it flips the switch, so the switch is found by its row. None when
    the stop has a name, is not a switch or a checkbox, or sits in no such row."""
    part = next((e for e in elements if e.index == stop.index), None)
    if stop.label or part is None or not part.checkable:
        return None
    named = {s.index: s for s in stops if s.actionable and s.label and s.index != stop.index}
    around = [e for e in elements
              if e.index in named and _pressable(e) and e.contains(*part.center)]
    return named[min(around, key=lambda e: e.area).index] if around else None


def _pressable(e: Element) -> bool:
    return e.clickable or e.long_clickable


def _actionable(e: Element) -> bool:
    return _pressable(e) or e.editable or e.checkable


def _takes_focus(e: Element, platform: PlatformProfile) -> bool:
    """The screen reader stops on it as an item of its own: it can be acted on, or it takes
    focus (and is not a scrolling list) and has something to say."""
    return _actionable(e) or (e.focusable and not platform.is_scroller(e)
                              and bool(e.label.strip()))


def _is_stop(e: Element, platform: PlatformProfile) -> bool:
    return _takes_focus(e, platform) or bool((e.text or e.desc).strip())


def _wraps_stops(frame: Element, stops: list[Element], platform: PlatformProfile) -> bool:
    """Other items that can be acted on sit inside this one (a scrim, a card, a list). On
    a platform whose toolkit wraps an item in an outer box of the same size that says it
    can be pressed (Jetpack Compose: `Toolkit.same_size_wrapper`), an item of the same
    size listed after it counts too: the one inside is the real item."""
    same_size = platform.wraps_same_size()
    return any(e is not frame and frame.contains(*e.center) and _actionable(e)
               and (e.area < frame.area
                    or (same_size and e.area == frame.area and e.index > frame.index))
               for e in stops)


def _already_read(e: Element, stops: list[Element]) -> bool:
    """A larger (or earlier) stop around this text already says the same words."""
    words = (e.text or e.desc).strip()
    return any(c is not e and (c.area > e.area or (c.area == e.area and c.index < e.index))
               and c.contains(*e.center) and words and words in c.label for c in stops)


def _state(e: Element) -> str:
    states = []
    if e.checkable:
        states.append("checked" if e.checked else "not checked")
    if e.selected:
        states.append("selected")
    if not e.enabled:
        states.append("disabled")
    return ", ".join(states)
