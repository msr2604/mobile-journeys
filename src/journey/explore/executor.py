"""The only place that touches the phone's input. Every action is put to the guard first.

`Executor.run` turns the model's `Action` into guarded device calls and says what happened
in words the model can use on its next turn ("refused: ...", "opened another app, came
back").

The model decides from a screen that is seconds old by the time it answers; a permission
dialog or an offer can appear meanwhile. So before any touch the screen is read again: the
guard judges that fresh screen, and if what is under the finger is no longer what the model
saw, nothing is pressed. "The same" is judged as `alike` judges a screen that is alive:
the control picked is still there, with the same label (its numbers may tick) and about the
same bounds, and the same controls are under the finger. A countdown that ticked or a
marker that moved elsewhere on a map holds nothing back.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

from journey.device.port import Device
from journey.errors import DeviceError
from journey.explore.alike import find_again, near, same_element
from journey.explore.turn import COORD_MAX, Action, ActionType
from journey.safety import Guard
from journey.safety.guard import Verdict, pressed
from journey.screen import Element, Observation

SCROLL_SHARE = 0.55          # of the scrolled area: new content with some overlap
WAIT_S = 2.0
BACK_TRIES = 3
MAX_SAID = 80                # characters of a label that a step's account quotes
CHANGED = ("the screen changed while you were deciding, so nothing was pressed; look at it "
           "again")


@dataclass(frozen=True, slots=True)
class Outcome:
    done: bool               # the action reached the phone
    detail: str              # what happened, for the model and the step log
    label: str = ""          # the label of what was acted on, if any
    target: int = -1         # its index among the screen's elements, when there is one


class Executor:
    def __init__(self, device: Device, guard: Guard,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._device = device
        self._guard = guard
        self._sleep = sleep

    def run(self, action: Action, obs: Observation) -> Outcome:
        try:
            match action.type:
                case ActionType.TAP | ActionType.LONG_PRESS:
                    return self._press(action, obs)
                case ActionType.TYPE:
                    return self._type(action, obs)
                case ActionType.CLEAR:
                    return self._clear(action, obs)
                case ActionType.SCROLL:
                    return self._scroll(action, obs)
                case ActionType.BACK:
                    self._device.press_back()
                    return Outcome(True, "went back")
                case ActionType.WAIT:
                    self._sleep(WAIT_S)
                    return Outcome(True, "waited")
                case ActionType.RESTART:
                    self.restart_app()
                    return Outcome(True, "reopened the app at its start")
        except DeviceError as err:
            return Outcome(False, f"the phone did not respond: {err}")

    def restart_app(self) -> None:
        self._device.stop(self._guard.app_package)
        self._device.launch(self._guard.app_package)

    def return_to_app(self) -> str:
        """Another app is in front: go back until ours is, else reopen it. Says what it did."""
        outside = self._device.foreground()
        for _ in range(BACK_TRIES):
            if not self._guard.left_app(self._device.foreground()):
                return f"that opened {outside} (outside the app); went back to the app"
            self._device.press_back()
        if self._guard.left_app(self._device.foreground()):
            self.restart_app()
            still = self._device.foreground()
            if self._guard.left_app(still):
                return (f"that opened {outside} (outside the app); going back and "
                        f"reopening the app did not leave it: {still} is in front, and "
                        "nothing is pressed there")
            return f"that opened {outside} (outside the app); the app was reopened"
        return f"that opened {outside} (outside the app); went back to the app"

    # ---- actions -------------------------------------------------------------------
    def _press(self, action: Action, obs: Observation) -> Outcome:
        el = _element(obs, action.element)
        point = el.center if el else _point(obs, action.x, action.y)
        if point is None:
            return Outcome(False, "refused: give an element index or x,y in 0..1000")
        label = el.label if el else _label_at(obs, *point)
        target = el.index if el else _index_at(obs, *point)
        held = action.type is ActionType.LONG_PRESS
        check = self._guard.check_long_press if held else self._guard.check_tap
        # the element picked goes to the guard too: it is judged whatever else lies
        # under its centre
        verdict = check(obs, *point, el)                  # what the model saw
        if not verdict.ok:
            return Outcome(False, f"refused by the guard: {verdict.reason}", label, target)
        now = self._device.observe(screenshot=False)      # what is there now
        again = find_again(now, el) if el else None
        if el is not None:
            if again is None:
                return Outcome(False, CHANGED, label, target)
            point = again.center                          # where it is now, a little moved
        if not _same_target(obs, now, point):
            return Outcome(False, CHANGED, label, target)
        verdict = check(now, *point, again)
        if not verdict.ok:
            return Outcome(False, f"refused by the guard: {verdict.reason}", label, target)
        if held:
            self._device.long_press(*point)
            return Outcome(True, f"long-pressed {label[:MAX_SAID]!r}", label, target)
        self._device.tap(*point)
        return Outcome(True, f"tapped {label[:MAX_SAID]!r}", label, target)

    def _type(self, action: Action, obs: Observation) -> Outcome:
        field = self._focus_field(action, obs, lambda f: self._guard.check_type(
            f, action.text, action.submit))
        if isinstance(field, Outcome):
            return field
        self._device.type_text(action.text)
        self._guard.note_typed(action.text)
        if action.submit:
            self._device.press_enter()
        used = obs.elements[action.element]               # as the saved screen has it
        return Outcome(True, f"typed {action.text!r}" + (" and pressed Enter" if action.submit
                                                        else ""), used.label, used.index)

    def _clear(self, action: Action, obs: Observation) -> Outcome:
        """Empty a text field that holds text (a wrong value, an old search), so a new one
        can be typed. Nothing is sent: no Enter."""
        el = _element(obs, action.element)
        if el is not None and el.editable and not el.text:
            return Outcome(False, "that field is already empty", el.label, el.index)
        field = self._focus_field(action, obs, self._guard.check_clear)
        if isinstance(field, Outcome):
            return field
        self._device.clear_text(len(field.text))
        used = obs.elements[action.element]               # as the saved screen has it
        return Outcome(True, f"cleared the text in {used.label or 'the field'!r}", used.label,
                       used.index)

    def _focus_field(self, action: Action, obs: Observation,
                     check: Callable[[Element], Verdict]) -> Element | Outcome:
        """Tap the text field `action` names, once `check` allows it on the screen the
        model saw and on the screen as it is now. Returns the field that now has the
        focus, or what stopped it."""
        el = _element(obs, action.element)
        if el is None:
            return Outcome(False, f"refused: {action.type.value} needs the index of a text field")
        verdict = check(el)
        if not verdict.ok:
            return Outcome(False, f"refused by the guard: {verdict.reason}", el.label)
        now = self._device.observe(screenshot=False)
        field = _element(now, action.element)
        if field is None or (field.cls, field.resource_id) != (el.cls, el.resource_id) \
                or not near(field.bounds, el.bounds, now.size) \
                or now.foreground != obs.foreground:
            return Outcome(False, CHANGED, el.label)
        verdict = check(field)
        if verdict.ok:
            # the field is focused with a tap, and a tap is a tap: whatever is under that
            # point now (something drawn over the field) is judged like any other
            verdict = self._guard.check_tap(now, *field.center)
        if not verdict.ok:
            return Outcome(False, f"refused by the guard: {verdict.reason}", el.label)
        self._device.tap(*field.center)            # focus the field
        # that tap may have opened something else (a sign-in sheet whose own field took
        # the focus): the text goes only into, or out of, the field that was judged
        after = self._device.observe(screenshot=False)
        target = _typing_into(after, field)
        if after.foreground != obs.foreground or target is None:
            return Outcome(False, CHANGED, el.label)
        verdict = check(target)
        if not verdict.ok:
            return Outcome(False, f"refused by the guard: {verdict.reason}", el.label)
        return target

    def _scroll(self, action: Action, obs: Observation) -> Outcome:
        direction = action.direction or "down"
        el = _element(obs, action.element)
        width, height = obs.size
        left, top, right, bottom = el.bounds if el and el.area > 0 else (
            0, int(height * 0.2), width, int(height * 0.85))
        cx, cy = (left + right) // 2, (top + bottom) // 2
        dx = int((right - left) * SCROLL_SHARE / 2)
        dy = int((bottom - top) * SCROLL_SHARE / 2)
        # the finger moves against the direction: to see further down, swipe up
        x1, y1, x2, y2 = {"down": (cx, cy + dy, cx, cy - dy), "up": (cx, cy - dy, cx, cy + dy),
                          "right": (cx + dx, cy, cx - dx, cy),
                          "left": (cx - dx, cy, cx + dx, cy)}[direction]
        verdict = self._guard.check_swipe(obs, x1, y1, x2, y2)
        if not verdict.ok:
            return Outcome(False, f"refused by the guard: {verdict.reason}")
        if self._device.foreground() != obs.foreground:
            return Outcome(False, CHANGED)
        hidden = self._device.hide_keyboard()
        now = self._device.observe(screenshot=False)      # what is there now, keyboard gone
        if now.foreground != obs.foreground:
            return Outcome(False, CHANGED)
        verdict = self._guard.check_swipe(now, x1, y1, x2, y2)
        if not verdict.ok:
            return Outcome(False, f"refused by the guard: {verdict.reason}")
        self._device.swipe(x1, y1, x2, y2)
        return Outcome(True, f"scrolled {direction}" + (" (keyboard closed first)" if hidden
                                                       else ""))


def _same_target(before: Observation, now: Observation, point: tuple[int, int]) -> bool:
    """The same app is in front and the same controls are under the point as when the
    model looked: each with the same label (numbers may tick) at about the same place.
    Anything else on the screen may have changed (a clock, a feed, a marker on a map)."""
    if before.foreground != now.foreground:
        return False
    was, there = pressed(before, *point), pressed(now, *point)
    return len(was) == len(there) and all(
        any(same_element(old, new, now.size) for old in was) for new in there)


def _typing_into(after: Observation, field: Element) -> Element | None:
    """The field that typed text would now go into, when it is the one that was tapped:
    the same kind and id, and holding the focus if the screen says which field does (the
    keyboard coming up may have moved it, so its place is not compared). None when the
    focus is in another field or the field is gone."""
    fields = [e for e in after.elements if e.editable]
    focused = [e for e in fields if e.focused]
    same = [e for e in (focused or fields)
            if (e.cls, e.resource_id) == (field.cls, field.resource_id)]
    return same[0] if same else None


def target_of(action: Action, obs: Observation) -> Element | None:
    """The control a tap or a long press would land on: the element picked, else the one
    under the point given. None for other actions, or when nothing is there."""
    if action.type not in (ActionType.TAP, ActionType.LONG_PRESS):
        return None
    el = _element(obs, action.element)
    if el is not None:
        return el
    point = _point(obs, action.x, action.y)
    index = _index_at(obs, *point) if point else -1
    return next((e for e in obs.elements if e.index == index), None) if index >= 0 else None


def _element(obs: Observation, index: int) -> Element | None:
    return obs.elements[index] if 0 <= index < len(obs.elements) else None


def _point(obs: Observation, x: int, y: int) -> tuple[int, int] | None:
    if not (0 <= x <= COORD_MAX and 0 <= y <= COORD_MAX):
        return None
    return x * obs.size[0] // COORD_MAX, y * obs.size[1] // COORD_MAX


def _index_at(obs: Observation, x: int, y: int) -> int:
    """The element a touch at (x, y) lands on: the smallest one there that can be pressed,
    else the smallest one with a label. -1 when nothing is there."""
    under = [e for e in obs.elements if e.contains(x, y) and e.area > 0]
    pressable = [e for e in under if e.clickable or e.long_clickable]
    named = pressable or [e for e in under if e.label]
    return min(named, key=lambda e: e.area).index if named else -1


def _label_at(obs: Observation, x: int, y: int) -> str:
    hits = [e for e in obs.elements if e.contains(x, y) and e.label]
    return min(hits, key=lambda e: e.area).label if hits else ""
