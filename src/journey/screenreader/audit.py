"""What stands in a screen-reader user's way on one screen, found by code.

Five checks, each the same for any app on Android or iOS, each tied to a published rule
(WCAG 2.2: 4.1.2 Name, Role, Value; 2.4.6 Headings and Labels; 2.5.8 Target Size, and the
platforms' own guidance of 48 dp on Android and 44 pt on iOS):

- unlabeled: a control with no name. The screen reader says only "button": the person
  cannot know what it does. This blocks. A picture or an icon with no name is filed apart
  (unlabeled_image): it also lacks a text alternative (1.1.1). Two things are not counted:
  a switch or a checkbox inside a row that has a name (the row is read out, and pressing
  it flips the switch), and a control cut off by the edge of its list (its label has
  scrolled out of view).
- vague label: a name that says nothing: a placeholder ("button", "image"), a resource
  name that leaked through ("ic_more_24"), or only a number ("7") on a screen that is not
  a keypad or a row of page numbers. This hinders.
- same label: several controls with the same name ("More options" five times). The person
  cannot tell which is which without exploring around each. This hinders.
- small target: a control smaller than 24 by 24 points, which is what the rule asks.
  Hard to hit for people with low vision or a tremor, and for anyone exploring by touch.
  This hinders. Three things are not counted, as the rule itself says: a link inside a
  sentence (it is as tall as its line); a small control with room around it (a circle 24
  points across at its middle touches no other control); and a control that is cut off
  by the edge of the screen or of the list it is in (it is scrolled half out of view).
  A size is written cut to a whole point, never rounded up: 23.6 reads 23, not 24.
  One that is under the platform's touch target (44 points; journey.platform) is noted
  as "tight": less than the platform advises (48 dp on Android, 44 points on iOS).
- order jump: the screen reader goes back up the screen (journey.screenreader.order), so
  the screen is heard out of order. This hinders.

What a web page shows inside the app is not judged at all (`embedded`): the simulated
reader does not model web content. The audit says which stops it left out for that. A
map's pins are judged, but not by their size: a pin is where it is because of what it
marks (WCAG's "essential" exception to 2.5.8).

Sizes are in points (dp on Android, pt on iOS), from the density the device reported with
the screen (`Observation.units_per_pixel`). A screen saved without it (an older walk) is
measured by a guess, and the finding says so: its shorter side is taken to be a typical
phone's width on its platform (journey.platform: 411 dp on Android, 390 points on iOS),
which is right to within a few points on phones and too large on tablets.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from journey.platform import ANDROID, PlatformProfile
from journey.screen import Element, Observation
from journey.screenreader.announce import Announcement, announce, row_of
from journey.screenreader.order import jumps

MIN_TARGET = 24              # points: what WCAG 2.2's 2.5.8 Target Size (Minimum) asks
EDGE_SLACK = 2               # pixels: this close to an edge is on it
# A placeholder a developer left, or a resource name that leaked through. Real words that
# happen to be short ("None", "View", "Item") are names like any other.
VAGUE = re.compile(r"(?i)^(button|btn|image|img|imageview|imagebutton|unlabeled|untitled|"
                   r"null|todo|[a-z]+(_[a-z0-9]+)+)$")
NUMBER = re.compile(r"^\d+$")
KEYPAD = 3                   # this many number-only controls: a keypad or page numbers
BLOCKS, HINDERS = "blocks", "hinders"


@dataclass(frozen=True, slots=True)
class Finding:
    kind: str                # unlabeled, unlabeled_image, vague_label, same_label,
    #                          small_target, tight_target, order_jump
    severity: str            # "blocks" or "hinders"
    index: int               # the element (the first one, for same_label)
    detail: str              # in plain words

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ScreenAudit:
    stops: list[Announcement]
    findings: list[Finding]
    embedded: frozenset[int] = frozenset()   # the stops inside a web page: not judged

    def to_dict(self) -> dict[str, Any]:
        return {"stops": [s.to_dict() for s in self.stops],
                "findings": [f.to_dict() for f in self.findings],
                "not_judged": len(self.embedded)}


def audit(screen: Observation, points_per_pixel: float | None = None,
          platform: PlatformProfile = ANDROID) -> ScreenAudit:
    """Every stop of the screen reader on `screen`, and what is wrong with them.
    `points_per_pixel`: the density to measure with, over the one the screen carries."""
    stops = announce(screen.elements, platform)
    good = platform.touch_target                 # points: under this a control is tight
    scale, guessed = platform.units_per_pixel(screen.size,
                                              points_per_pixel or screen.units_per_pixel)
    # a screen saved without its density is measured as a typical phone: say so
    guess = " (a guess: the screen's density was not saved)" if guessed else ""
    by_index = {e.index: e for e in screen.elements}
    inside = embedded(screen.elements, platform)
    pins = within(screen.elements, platform.is_map, platform)
    every, stops = stops, [s for s in stops if s.index not in inside]
    numbers = sum(1 for s in stops if s.actionable and NUMBER.match(s.label))
    pictures = dict(platform.roles).get("image", ())
    findings = []
    for stop in stops:
        if not stop.actionable or "disabled" in stop.state:
            continue
        element = by_index[stop.index]
        what = stop.role or "control"
        x1, y1, x2, y2 = element.bounds
        width, height = (x2 - x1) * scale, (y2 - y1) * scale
        size = min(width, height)
        cut_off = size < MIN_TARGET and _cut_off(element, screen)
        if not stop.label:
            if not cut_off and row_of(stop, screen.elements, stops) is None:
                picture = any(word in element.kind for word in pictures)
                findings.append(Finding("unlabeled_image" if picture else "unlabeled",
                                        BLOCKS, stop.index,
                                        f"a {what} with no name: a simulated screen reader "
                                        f"says only \"{stop.text}\""))
        elif ((VAGUE.match(stop.label) or (NUMBER.match(stop.label) and numbers < KEYPAD))
              and not _in_a_sentence(element, screen)):
            findings.append(Finding("vague_label", HINDERS, stop.index,
                                    f"the {what} is named \"{stop.label}\", which does not "
                                    "say what it does"))
        if (0 < size < good and not cut_off and stop.index not in pins
                and not _in_a_sentence(element, screen)):
            # under 24 breaks the rule, unless there is room around it; under the touch
            # target is merely smaller than the platforms advise
            breaks = size < MIN_TARGET and _crowded(element, screen, scale)
            kind, need = ("small_target", MIN_TARGET) if breaks else (
                "tight_target", good)
            findings.append(Finding(kind, HINDERS, stop.index,
                                    f"\"{stop.label or UNNAMED}\" is "
                                    + ("about " if guessed else "")
                                    + f"{int(width)} by {int(height)} points{guess}; "
                                    + (f"the rule asks for at least {need} by {need}"
                                       if kind == "small_target" else
                                       f"the platform advises at least {need} by {need}")))
    names = Counter(s.label.lower() for s in stops if s.actionable and s.label)
    for label, count in names.items():
        if count > 1:
            first = next(s for s in stops if s.actionable and s.label.lower() == label)
            findings.append(Finding("same_label", HINDERS, first.index,
                                    f"{count} controls are all named \"{first.label}\": "
                                    "they cannot be told apart by ear"))
    for before, after in jumps(stops, screen.elements, platform):
        findings.append(Finding("order_jump", HINDERS, after.index,
                                f"after \"{before.text}\" the screen reader goes back up "
                                f"the screen to \"{after.text}\": the screen is heard out "
                                "of order"))
    return ScreenAudit(every, findings, frozenset(s.index for s in every if s.index in inside))


def embedded(elements: tuple[Element, ...] | list[Element],
             platform: PlatformProfile = ANDROID) -> frozenset[int]:
    """The elements a web page shows inside the app (the platform says which views show
    one)."""
    return within(elements, lambda e: e.kind.endswith(platform.content_kinds), platform)


def within(elements: tuple[Element, ...] | list[Element], is_view: Callable[[Element], bool],
           platform: PlatformProfile = ANDROID) -> frozenset[int]:
    """The elements a view (`is_view`) holds: those listed right after it, up to the first
    one that has an id of the app's own, lies outside the view, or is as large as it. What
    is listed after that is the app's own again: a toolbar or a button drawn over it."""
    inside: set[int] = set()
    view: Element | None = None
    for e in elements:
        if e.area <= 0:
            continue
        if is_view(e):
            view = e
        elif view is not None:
            if (platform.is_own_id(e.resource_id) or not view.contains(*e.center)
                    or e.area >= view.area):
                view = None
            else:
                inside.add(e.index)
    return frozenset(inside)


UNNAMED = "a control with no name"


def _cut_off(control: Element, screen: Observation) -> bool:
    """The control's short side ends on the edge of the screen, or of something that
    scrolls and holds it: what is left of it is part of a control scrolled half out of
    view. (A row as wide as its list touches the list's sides without being cut: its width
    is not its short side.)"""
    x1, y1, x2, y2 = control.bounds
    frames = [(0, 0, *screen.size)] + [
        e.bounds for e in screen.elements
        if e.scrollable and e is not control and e.area > 0
        and e.bounds[0] <= x1 and e.bounds[1] <= y1 and x2 <= e.bounds[2] and y2 <= e.bounds[3]]
    flat = y2 - y1 <= x2 - x1                    # its height is its short side
    return any(abs(a - b) <= EDGE_SLACK
               for fx1, fy1, fx2, fy2 in frames
               for a, b in (((y1, fy1), (y2, fy2)) if flat else ((x1, fx1), (x2, fx2))))


def _crowded(control: Element, screen: Observation, scale: float) -> bool:
    """A circle `MIN_TARGET` points across, at the middle of this small control, touches
    another control. The rule lets a small target be when it has that much room."""
    cx, cy = control.center
    reach = MIN_TARGET / 2 / scale                # the circle's radius, in pixels
    x1, y1, x2, y2 = control.bounds
    for other in screen.elements:
        if other is control or other.area <= 0 or not (other.clickable or other.long_clickable):
            continue
        ox1, oy1, ox2, oy2 = other.bounds
        if ox1 <= x1 and oy1 <= y1 and x2 <= ox2 and y2 <= oy2:
            continue                             # what holds it is not beside it
        dx = max(ox1 - cx, 0, cx - ox2)
        dy = max(oy1 - cy, 0, cy - oy2)
        if dx * dx + dy * dy < reach * reach:
            return True
    return False


def _in_a_sentence(control: Element, screen: Observation) -> bool:
    """The control is a link inside running text: it has words of its own, it is about as
    tall as a line of text, text touches it on its line, and that line holds plain text.
    (Buttons in a row have other buttons beside them; a switch beside its label has no
    words of its own; a button at the far end of a heading does not touch it.)"""
    if not (control.text or control.desc).strip() or control.checkable or control.editable:
        return False
    x1, y1, x2, y2 = control.bounds
    height = max(1, y2 - y1)
    touches = plain = False
    for other in screen.elements:
        if other is control or not (other.text or other.desc).strip() or other.area <= 0:
            continue
        if other.editable or other.checkable:
            continue
        ox1, oy1, ox2, oy2 = other.bounds
        if ox1 <= x1 and oy1 <= y1 and x2 <= ox2 and y2 <= oy2:
            continue                             # the text around a control is its own label
        on_line = min(y2, oy2) - max(y1, oy1) >= 0.5 * height
        if not on_line or height > 1.5 * max(1, oy2 - oy1):
            continue
        touches = touches or max(ox1 - x2, x1 - ox2) <= height    # right beside it
        plain = plain or not (other.clickable or other.long_clickable)
    return touches and plain
