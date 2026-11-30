"""How the agent perceives a screen, and extra checks to run on each new screen.

By default the agent sees: it gets the screenshot and the list of elements. A walk can be
given another `ScreenView` instead, for example one that passes on only what a screen
reader would say (journey.screenreader.ByEar), to find out whether the journey can be done
that way. The explorer does not know what the view is for; it only asks it to describe the
screen.

A `Probe` looks at each kind of screen the walk reaches for the first time (does this
screen move by itself?) and what it finds is saved next to the screenshot. Probes are
given to the walk from outside too. A probe is handed a way to look at the screen and
nothing else: it cannot touch the phone, so it cannot get around the guard.

A `Variant` is the same screen shown another way: in dark mode, with larger text, in
another language. One walk can keep a picture of each new kind of screen under every
variant it is given, instead of the whole journey being walked again for each. The walk
only knows that a variant can be shown for a moment and then put back; what it changes on
the phone is the business of whoever made it. Nothing is pressed while a variant shows.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, Protocol

from journey.explore import prompts
from journey.screen import Observation

Look = Callable[[], Observation]         # the screen as it is now (elements, no picture)
Probe = Callable[[Look, Observation], dict[str, Any] | None]


class Variant(Protocol):
    name: str                # "dark", "large-text", "language=fr"

    def shown(self) -> AbstractContextManager[None]:
        """While inside, the phone shows the screen this way; on leaving it is put back."""
        ...


class ScreenView(Protocol):
    rules: str               # added to the agent's rules for this walk ("" for none)
    points: bool             # may the agent touch a point (x, y) that is no listed item?

    def describe(self, obs: Observation) -> tuple[str, tuple[bytes, ...]]:
        """The screen as text for the prompt, and the pictures to send with it."""
        ...

    def read_on(self, ask: str) -> str:
        """The agent asked (by a "wait" with this text) to be told more of the same
        screen than one description holds: the next part of a long list. The view's
        answer in words, the next description then starting there; "" when the text is no
        such request. Nothing on the phone is touched."""
        ...


class Sighted:
    """The default: the list of elements and the screenshot."""

    rules = ""
    points = True

    def describe(self, obs: Observation) -> tuple[str, tuple[bytes, ...]]:
        return prompts.screen_block(obs), (obs.png,)

    def read_on(self, ask: str) -> str:
        return ""
