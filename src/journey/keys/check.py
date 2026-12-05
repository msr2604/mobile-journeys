"""Can a journey be done with a keyboard, without touching the screen?

Some people cannot use a touch screen and use a keyboard. With one, focus moves from one
control to the next, and the focused control is activated. WCAG 2.2 asks for it in 2.1.1
Keyboard, and in 2.5.1 Pointer Gestures that nothing needs a swipe along a path with no
other way.

For each step of a journey, with the screen's elements and the control that was used:

- the control must say it can take focus. If it does not, no key gets to it.
- a long press is fine on a control that says it takes one: a held Enter key can make
  it. On a control that does not say so, only a finger can (2.1.1).
- a sideways swipe is fine on something that says it scrolls: keys scroll it. Anywhere
  else it is a gesture only a finger can make (2.5.1).

What this is and is not. The check reads what each screen says about itself, so it finds
controls that say they cannot take focus. It presses no key: the order focus moves in,
whether focus can be seen, and whether it gets trapped are not looked at. "Can take focus"
is the control's own word, and on a screen drawn by a toolkit of its own (Flutter) that
word is about the screen reader's focus, so a clean result there says little about a
keyboard. A switch (Android's Switch Access) works through the same actions a screen
reader uses, not through key focus: this check says nothing about it. A tap on a point
with no element under it cannot be checked, and the result says so.

All of this is code, with no model.
"""

from dataclasses import asdict, dataclass, field
from typing import Any

from journey.screen import Element, Observation

CAN, HARD, BLOCKED, UNKNOWN = "can be done", "hard", "blocked", "not checked"
OK, UNREACHABLE, GESTURE, HELD, SKIPPED = "ok", "unreachable", "gesture", "held", "skipped"
MIDDLE = 0.525               # of the screen's height: where a scroll with no target swipes
PRESSES = ("tap", "type", "clear")
NO_ELEMENT = "it was a tap on a point with no element under it, so it could not be checked"


@dataclass(frozen=True, slots=True)
class Step:
    """One step of a walked journey, as input."""

    screen: Observation
    kind: str                            # tap, long_press, type, scroll, back, ...
    target: int = -1                     # the element that was used
    name: str = ""                       # what this screen is
    direction: str = ""                  # for a scroll: down, up, left, right


@dataclass(frozen=True, slots=True)
class StepResult:
    number: int
    screen: str
    outcome: str                         # ok, unreachable, gesture, skipped
    control: str                         # the control's name
    why: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class KeysResult:
    verdict: str                         # can be done, hard, blocked, not checked
    summary: str
    steps: list[StepResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"verdict": self.verdict, "summary": self.summary,
                "steps": [s.to_dict() for s in self.steps]}


def check(steps: list[Step]) -> KeysResult:
    """Can this journey be done with a keyboard?"""
    results = [_step(number, step) for number, step in enumerate(steps, 1)]
    judged = [r for r in results if r.outcome != SKIPPED]
    points = sum(1 for r in results if r.why == NO_ELEMENT)
    left = (f"; {points} taps on a point with no element under it were not checked"
            if points else "")
    if not judged:
        return KeysResult(UNKNOWN, "the screens of this walk do not say which controls can "
                                   "take focus, so nothing could be checked", results)
    stuck = [r for r in judged if r.outcome == UNREACHABLE]
    gestures = [r for r in judged if r.outcome in (GESTURE, HELD)]
    if stuck:
        first = stuck[0]
        return KeysResult(BLOCKED, f"blocked at step {first.number} "
                          f"({first.screen or 'a screen'}): {first.why}{left}", results)
    if gestures:
        first = gestures[0]
        return KeysResult(HARD, f"{len(gestures)} of {len(judged)} steps need a gesture, "
                          f"first at step {first.number}: {first.why}{left}", results)
    # a tap that could not be checked leaves it open whether the journey can be done
    return KeysResult(HARD if points else CAN, f"all {len(judged)} controls this journey "
                      f"uses say they can take focus{left}", results)


def _step(number: int, step: Step) -> StepResult:
    def result(outcome: str, control: str, why: str) -> StepResult:
        return StepResult(number=number, screen=step.name, outcome=outcome, control=control,
                          why=why)

    target = next((e for e in step.screen.elements if e.index == step.target), None)
    if step.kind == "long_press":
        if target is not None and target.long_clickable:
            return result(OK, _name(target), "")     # it says so: a held key can
        return result(HELD, _control(step), "it was done with a long press on a control "
                      "that does not say it takes one, so a keyboard cannot make it; it "
                      "needs another way to do the same")
    if step.kind == "scroll" and step.direction in ("left", "right"):
        width, height = step.screen.size
        at = target.center if target is not None else (width // 2, int(height * MIDDLE))
        if any(e.scrollable and e.area > 0 and e.contains(*at) for e in step.screen.elements):
            return result(OK, "", "")                # it says it scrolls: keys can scroll it
        return result(GESTURE, "", "it was done with a sideways swipe on something that "
                      "does not say it scrolls; there must be buttons or another way to "
                      "move the same content")
    if step.kind == "tap" and target is None:
        return result(SKIPPED, "", NO_ELEMENT)
    if step.kind not in PRESSES or target is None:
        return result(SKIPPED, "", "this step needs no single control")
    name = _name(target)
    if not any(e.focusable for e in step.screen.elements):
        return result(SKIPPED, name, "this screen does not say which controls can take focus")
    return result(OK, name, "") if _focus_holder(target, step.screen) else result(
        UNREACHABLE, name, f"\"{name}\" does not say it can take focus, so a keyboard "
                           "cannot get to it")


def out_of_reach(screen: Observation) -> list[str]:
    """The named controls on one screen that neither take focus themselves nor sit in
    something that does. For judging a single screen, with no walk to say what is used."""
    names = [_name(e) for e in screen.elements
             if e.clickable and e.area > 0 and e.label.strip()
             and not _focus_holder(e, screen)]
    return list(dict.fromkeys(names))


def _focus_holder(target: Element, screen: Observation) -> bool:
    """The control itself, the smallest control around it, or (for a row) its list can
    take focus."""
    if target.focusable:
        return True
    around = [e for e in screen.elements if e is not target and e.area > 0
              and e.contains(*target.center) and (e.clickable or e.focusable)]
    if target.in_list and any(e.focusable and e.scrollable for e in around):
        return True          # a row of a list: the list takes focus, arrow keys pick the row
    return bool(around) and min(around, key=lambda e: e.area).focusable


def _control(step: Step) -> str:
    target = next((e for e in step.screen.elements if e.index == step.target), None)
    return _name(target) if target else ""


def _name(e: Element) -> str:
    return " ".join(e.label.split())[:60] or "a control with no name"
