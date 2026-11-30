"""What journey needs from a phone, whatever drives it (adb today, a simulator later).

Everything here is plain data: the screen as elements, the names of the code screens in
front. How a platform reads them is its adapter's business (journey.device.android), so
the explorer never parses a platform's own output.

The device adapter is deliberately dumb: it reads the screen and performs raw input. It
never decides whether an action is allowed; the explorer's executor asks the guard first
(journey.safety), and nothing else calls these input methods.
"""

from typing import Protocol

from journey.screen import Element, Observation

__all__ = ["Device", "Element", "Observation"]


class Device(Protocol):
    serial: str

    def observe(self, screenshot: bool = True) -> Observation:
        """One look. Without the screenshot it is a quick glance: elements and foreground.
        It carries `units_per_pixel()` too, so sizes can be told in dp or points."""
        ...
    def units_per_pixel(self) -> float | None:
        """How many device-independent units one pixel is (dp on Android, points on iOS),
        as the device reports its screen; None when it cannot say."""
        ...
    def tap(self, x: int, y: int) -> None: ...
    def long_press(self, x: int, y: int) -> None: ...
    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 400) -> None: ...
    def type_text(self, text: str) -> None: ...
    def clear_text(self, chars: int) -> None:
        """Empty the text field that has the focus, which holds `chars` characters. Nothing
        is sent: no Enter."""
        ...
    def press_back(self) -> None: ...
    def press_enter(self) -> None: ...
    def hide_keyboard(self) -> bool: ...
    def launch(self, package: str) -> None: ...
    def stop(self, package: str) -> None: ...
    def foreground(self) -> str: ...
    def showing(self, package: str) -> tuple[str, ...]:
        """The class names of the app's code screens in front, outermost first; () when
        none can be told. For coverage only: the explorer's model never sees them."""
        ...
