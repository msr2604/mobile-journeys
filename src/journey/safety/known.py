"""A stricter guard for a walk in a language the guard cannot read.

The guard goes by words: "Delete account", "Pay now". With the app set to another
language most of those words are gone, so the guard can no longer tell what a button
does. A walk in another language is therefore held to a simpler rule, still in code:

    only a control that an earlier walk already pressed, in the language the guard
    reads, may be pressed, and only in the way it was pressed.

Controls are matched without their words, by what does not change with the language:

- a control with an id of its own: by that id
- a control with no id that holds a text with an id (a row around a titled item): by the
  text's id
- a control with no id anywhere: by the kind of screen it is on, the smallest part of
  that screen with an id that it sits in, its kind, and whether it is a row of a list
  (any row of that list then matches: rows are one kind of thing) or, outside a list, its
  position among its like

A control whose own id is one of the system's shared ids is never matched:
"android:id/button1" is the yes-button of every dialog, so a dialog's buttons are not
pressed in such a walk. A control that cannot be matched is refused. A tap, a long press
and typing are kept apart: a field the earlier walk only tapped is not typed into, and a
control it only tapped is not long-pressed. Everything the ordinary guard refuses is
refused as before.

Known limit, stated plainly: rows of one list match each other. If a list holds both the
row the earlier walk pressed and a harmful row with no id, this rule does not tell them
apart; the ordinary guard's own words (it knows the main ones in several languages) and
the fixed list of journeys are what is left there.

An app whose screens have no ids at all cannot be walked this way; that is said plainly
instead of walking it unguarded.
"""

from collections.abc import Iterable

from journey.safety.guard import Guard, Verdict, _refuse
from journey.screen import Element, Observation, kind_of

SHARED_ID = "android:"          # ids every app shares: they say nothing about what is pressed
REFUSED = ("in a walk in another language only controls that the plain walk already pressed "
           "are pressed, because the guard cannot read these words")


def receiver(obs: Observation, x: int, y: int) -> Element | None:
    """The control that takes a touch at (x, y): the smallest thing there that can be
    tapped or typed into, or else the smallest named thing."""
    under = [e for e in obs.elements if e.area > 0 and e.contains(x, y)]
    takes = [e for e in under if e.clickable or e.long_clickable or e.editable]
    named = [e for e in under if e.label.strip() or e.resource_id]
    return min(takes or named, key=lambda e: e.area, default=None)


def own_id(el: Element | None) -> str:
    """The control's own id, or "" when it has none or only one that every app shares."""
    if el is None or not el.resource_id or el.resource_id.startswith(SHARED_ID):
        return ""
    return el.resource_id


def identity(obs: Observation, x: int, y: int) -> str:
    """What the control at (x, y) is, said without its words ("" when it cannot be said)."""
    control = receiver(obs, x, y)
    if control is None or control.resource_id.startswith(SHARED_ID):
        return ""                                # nothing there, or an id every app shares
    if own_id(control):
        return control.resource_id
    home = min((e for e in obs.elements if e.area > 0 and e.contains(x, y) and own_id(e)),
               key=lambda e: e.area, default=None)
    if home is None:
        return ""
    if home.area <= control.area:
        return f"{home.resource_id}@"            # a text with an id, inside the control
    # no id of its own: where it sits, and on which kind of screen. Without the screen, the
    # second plain button of one screen would be the second plain button of every screen
    place = f"{kind_of(obs.elements)}|{home.resource_id}>{control.cls.rsplit('.', 1)[-1]}"
    if control.in_list:
        return f"{place}>row"
    like = sorted((e for e in obs.elements
                   if e.area > 0 and not e.resource_id and not e.in_list
                   and (e.clickable or e.long_clickable or e.editable)
                   and e.cls == control.cls and home.contains(*e.center)),
                  key=lambda e: (e.bounds[1], e.bounds[0]))
    return f"{place}>{like.index(control) if control in like else 0}"


def known_controls(presses: Iterable[tuple[Observation, int]]) -> frozenset[str]:
    """What a walk pressed, said without words. `presses`: for each tap, long press or
    typing of that walk, the screen and the index of the element that was used."""
    known = set()
    for obs, target in presses:
        el = next((e for e in obs.elements if e.index == target), None)
        if el is None:
            continue
        for found in (own_id(el), identity(obs, *el.center)):
            if found:
                known.add(found)
    return frozenset(known)


class KnownPresses(Guard):
    """The ordinary guard, and on top of it: only known controls are pressed, each only in
    the way the earlier walk used it. `tapped`: the controls it tapped (the fields it
    typed into among them, since typing starts with a tap on the field); `typed`: the
    fields it typed into; `held`: the controls it long-pressed."""

    def __init__(self, app_package: str, tapped: frozenset[str],
                 typed: frozenset[str] = frozenset(), held: frozenset[str] = frozenset(),
                 restorable: bool = False) -> None:
        super().__init__(app_package, restorable)
        self.tapped = tapped | typed
        self.typed = typed
        self.held = held

    def check_tap(self, obs: Observation, x: int, y: int) -> Verdict:
        verdict = super().check_tap(obs, x, y)
        if not verdict.ok:
            return verdict
        return verdict if identity(obs, x, y) in self.tapped else _refuse(REFUSED)

    def check_long_press(self, obs: Observation, x: int, y: int) -> Verdict:
        verdict = super().check_tap(obs, x, y)
        if not verdict.ok:
            return verdict
        return verdict if identity(obs, x, y) in self.held else _refuse(REFUSED)

    def check_type(self, el: Element, text: str, submit: bool) -> Verdict:
        verdict = super().check_type(el, text, submit)
        if not verdict.ok:
            return verdict
        return verdict if own_id(el) in self.typed else _refuse(REFUSED)
