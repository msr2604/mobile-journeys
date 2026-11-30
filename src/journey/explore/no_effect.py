"""Controls whose press changed nothing on this screen.

An agent that taps a decorative chip or the background of a map sees the same screen come
back, and is tempted to tap it again. A second press of a control whose first press did
nothing is a wasted move, and a run of them is how a walk runs out of moves. The agent is
asked not to; code makes sure: until the screen changes, the same press on the same
control is refused, with a reason the agent reads on its next turn.

What "the same control" is comes from `alike`: the same identity and label at about the
same place. What "changed nothing" is, the mover decides from its looks (see
`Mover._unchanged`). Remembered per screen: any change of screen forgets it all.
"""

from journey.explore.alike import is_again
from journey.explore.turn import ActionType
from journey.screen import Element

PRESSES = (ActionType.TAP, ActionType.LONG_PRESS)
REFUSED = ("refused: your last {press} on {label} changed nothing on this screen, so it is "
           "not made again here. Pick another control, scroll, or open a menu")


class NoEffect:
    """The presses that changed nothing on the screen in front, until it changes."""

    def __init__(self) -> None:
        self._dead: list[tuple[ActionType, Element]] = []
        self._last: tuple[ActionType, Element] | None = None    # the press just made

    def pressed(self, kind: ActionType, control: Element | None) -> None:
        """The move just made: a press on `control`, or (None) no press at all."""
        self._last = (kind, control) if control is not None and kind in PRESSES else None

    def saw(self, changed: bool) -> None:
        """What the move just made came to: a change of screen forgets every press; a
        press that changed nothing is remembered. Each press is judged once."""
        if changed:
            self._dead.clear()
        elif self._last is not None:
            self._dead.append(self._last)
        self._last = None

    def forget(self) -> None:
        """A new screen for certain (the app was reopened)."""
        self._dead.clear()
        self._last = None

    def refusal(self, kind: ActionType, target: Element | None,
                size: tuple[int, int]) -> str:
        """Why this press is not made, or "" when it may be."""
        if target is None or kind not in PRESSES:
            return ""
        for was, control in self._dead:
            if was is kind and is_again(control, target, size):
                press = "long press" if kind is ActionType.LONG_PRESS else "tap"
                label = f'"{target.label[:40]}"' if target.label else "that control"
                return REFUSED.format(press=press, label=label)
        return ""
