"""When two looks at a screen that is alive show the same screen.

Some screens never hold still: a map with a vehicle moving on it, a countdown to the next
bus, a clock. Compared element by element, two glances at them always differ, so the wait
for the screen to come to rest always ran out, and a move the model had chosen was held
back because "the screen changed". Yet a person sees the same screen, and a tap aimed at a
button on it lands on that button.

So two looks are *alike* when they have the same structure: the same elements, with the
same ids, labels and state, at about the same places. Two kinds of difference are let pass:

- text that only ticks: the same words with other numbers ("5 min" and "4 min", "12:01"
  and "12:02")
- elements that moved, when all the moving stays inside a small part of the screen (a
  marker on a map)

An element that comes or goes, a label that says something else, a switch that flips, or
much of the screen moving (a list still scrolling) is a change. Code decides this from the
screen's elements alone, so it holds for any app on any platform.
"""

import re

from journey.screen import Element, Observation

NEAR_SHARE = 0.01            # of the screen's longer side: as good as the same place
SMALL_SHARE = 0.03           # of the screen's area: moving inside this much of it is small

Box = tuple[int, int, int, int]
_NUMBER = re.compile(r"\d+")


def ticked(label: str) -> str:
    """A label with its numbers taken out: "Arrives in 5 min" and "Arrives in 4 min" are
    the same words."""
    return _NUMBER.sub("#", " ".join(label.split()))


def identity(e: Element) -> tuple[object, ...]:
    """What an element is, apart from where it is and the numbers in its label."""
    return (e.package, e.cls, e.resource_id, ticked(e.label), e.checked, e.selected,
            e.enabled, e.clickable, e.editable)


def near(a: Box, b: Box, size: tuple[int, int]) -> bool:
    """Two boxes at about the same place on a screen of `size`."""
    room = max(1, round(max(size) * NEAR_SHARE))
    return all(abs(p - q) <= room for p, q in zip(a, b, strict=True))


def same_element(a: Element, b: Element, size: tuple[int, int]) -> bool:
    """`b` is `a` again: the same identity, at about the same place."""
    return identity(a) == identity(b) and near(a.bounds, b.bounds, size)


def is_again(a: Element, b: Element, size: tuple[int, int]) -> bool:
    """`b` is `a` again with the very same label: a number in a control's own name counts
    ("Bus 44" is not "Bus 45")."""
    return a.label == b.label and same_element(a, b, size)


def find_again(obs: Observation, wanted: Element) -> Element | None:
    """The element of `obs` that is `wanted` again (`is_again`), the nearest one if several
    are. None when it is gone, says something else, or moved more than a little."""
    found = [e for e in obs.elements if e.area > 0 and is_again(wanted, e, obs.size)]
    return min(found, key=lambda e: _distance(e.bounds, wanted.bounds), default=None)


def alike(a: Observation, b: Observation) -> bool:
    """Do two looks show the same screen, apart from text that ticks and a little moving
    in a small area? See the module's notes."""
    if a.foreground != b.foreground:
        return False
    moved = moved_boxes(a, b)
    if moved is None:
        return False
    if not moved:
        return True
    width, height = a.size
    return _area(_union(moved)) <= SMALL_SHARE * max(1, width * height)


def moved_boxes(a: Observation, b: Observation) -> list[Box] | None:
    """Where elements moved between two looks: the boxes they left and the boxes they came
    to. None when the screens differ by more than moving (an element came or went, or a
    label or a state changed)."""
    before, after = _grouped(a.elements), _grouped(b.elements)
    if before.keys() != after.keys():
        return None
    moved: list[Box] = []
    for key, was in before.items():
        now = after[key]
        if len(was) != len(now):
            return None
        for old, new in zip(was, now, strict=True):
            if not near(old, new, a.size):
                moved += [old, new]
    return moved


def _grouped(elements: tuple[Element, ...]) -> dict[tuple[object, ...], list[Box]]:
    """The boxes of the elements on show, by identity, in the screen's own order."""
    groups: dict[tuple[object, ...], list[Box]] = {}
    for e in elements:
        if e.area > 0:
            groups.setdefault(identity(e), []).append(e.bounds)
    return groups


def _union(boxes: list[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _area(box: Box) -> int:
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def _distance(a: Box, b: Box) -> int:
    return sum(abs(p - q) for p, q in zip(a, b, strict=True))
