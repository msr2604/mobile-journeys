"""What journey needs from a phone, whatever drives it (adb today, a simulator later).

The device adapter is deliberately dumb: it reads the screen and performs raw input. It
never decides whether an action is allowed; the explorer's executor asks the guard first
(journey.safety), and nothing else calls these input methods.
"""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(slots=True)
class Element:
    """One node of the screen as a screen reader would get it."""

    index: int
    cls: str
    text: str = ""
    desc: str = ""
    resource_id: str = ""
    package: str = ""
    bounds: tuple[int, int, int, int] = (0, 0, 0, 0)
    clickable: bool = False
    long_clickable: bool = False
    scrollable: bool = False
    checkable: bool = False
    checked: bool = False
    enabled: bool = True
    focused: bool = False
    password: bool = False
    selected: bool = False
    editable: bool = False
    in_list: bool = False                       # a row or card inside a scrolling list
    child_text: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        own = (self.desc or self.text).strip()
        return own or " ".join(dict.fromkeys(t for t in self.child_text if t)).strip()

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2

    @property
    def area(self) -> int:
        x1, y1, x2, y2 = self.bounds
        return max(0, x2 - x1) * max(0, y2 - y1)

    @property
    def actionable(self) -> bool:
        return self.enabled and self.area > 0 and (
            self.clickable or self.long_clickable or self.scrollable or self.editable)

    def contains(self, x: int, y: int) -> bool:
        x1, y1, x2, y2 = self.bounds
        return x1 <= x <= x2 and y1 <= y <= y2


@dataclass(frozen=True, slots=True)
class Observation:
    """One look at the phone."""

    png: bytes                                   # empty for a glance without a picture
    elements: tuple[Element, ...]
    foreground: str                              # package of the window in front
    size: tuple[int, int]                        # screen width, height in pixels
    keyboard: bool = False


class Device(Protocol):
    serial: str

    def observe(self, screenshot: bool = True) -> Observation:
        """One look. Without the screenshot it is a quick glance: elements and foreground."""
        ...
    def tap(self, x: int, y: int) -> None: ...
    def long_press(self, x: int, y: int) -> None: ...
    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 400) -> None: ...
    def type_text(self, text: str) -> None: ...
    def press_back(self) -> None: ...
    def press_enter(self) -> None: ...
    def hide_keyboard(self) -> bool: ...
    def launch(self, package: str) -> None: ...
    def stop(self, package: str) -> None: ...
    def foreground(self) -> str: ...
    def showing(self, package: str) -> str:
        """Raw text describing which of the app's screens is in front (for coverage)."""
        ...
