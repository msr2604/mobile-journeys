"""Keeping a picture of each new screen under other settings (dark mode, larger text,
another language), while a walk goes on.

Nothing is pressed while a variant shows. A screen is taken once per frame: an article is
not taken again each time it has scrolled.

Switching a setting makes an app draw its screen again, and some screens do not come
back: an open menu or drawer closes. Each picture says whether it shows the same screen;
one that does not is kept for a person to look at and never judged.

When the screen is gone afterwards, nothing is pressed to bring it back. Code cannot tell
a menu that the switch closed from a short message that went away by itself, and
pressing "Save" a second time would undo it. The agent is told (`CLOSED`), and decides
its next move as ever, looking at the screen.

What does not survive one switch is not photographed under the others: once a picture
shows another screen, the screen is gone, and the pictures after it would be of something
else. What the same move opens is not captured again, in this walk, on this kind of
screen. When the switch closed what a named control opened on top of the screen the move
was made on (a menu, a panel, a find bar: the app is back on that screen), the same
control is taken to open the same kind of thing on any screen ("More options" opens a
menu wherever it is), and what it opens is not captured anywhere in this walk. What such
a move opened is also known by its own ids, over the screen beneath: it is not captured
again whichever move came last (a find bar stays open over several moves, each making a
new frame).

Putting the phone back makes the app draw the screen again; the look afterwards waits up
to `RESTORED_SETTLE_S` for it to come to rest, so the next move is not made on a screen
still being drawn.

A variant the phone could not show is tried again the next time this screen is seen, up
to `CAPTURE_TRIES` times. A setting that could not be put back ends the walk
(`NotRestoredError`): nothing is pressed on a phone that is still switched.
"""

import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from journey.errors import DeviceError, NotRestoredError
from journey.explore.view import Variant
from journey.platform import PlatformProfile
from journey.screen import SAME_FRAME, Element, Observation

log = logging.getLogger(__name__)

CAPTURE_TRIES = 2            # times a variant may fail to show before the walk stops asking
# Putting the phone back makes the app draw its screen again (an article reloads), and
# with a slow screen reader the usual wait ran out before it was done: the next move was
# then made on a screen still being drawn. The look after the pictures may wait longer;
# it waits only while the screen is still changing.
RESTORED_SETTLE_S = 10.0
CLOSED = ("the screen changed while it was being photographed in other settings: a menu "
          "or sheet may have closed, or a short message may have gone away by itself. "
          "Look at the screenshot. Open it again only if the journey still needs it, and "
          "do not repeat a move that has already done its work (saved, switched, added)")

Shots = dict[str, tuple[Observation, bool]]     # per variant: what was seen, the same screen


@dataclass(frozen=True, slots=True)
class LastMove:
    """The move that led to the screen now showing."""

    kind: str                    # the kind of screen it was made on
    said: str                    # the move in words: 'tap "Contents"'
    named: bool = False          # the control had a name: 'tap "More options"', not 'tap element 4'
    made_on: tuple[Element, ...] = ()    # the screen it was made on

    def keys(self) -> tuple[str, ...]:
        """How the move is known among the moves that open what a switch closes: on this
        kind of screen, and, for a named control, the words alone."""
        return (f"{self.kind}\n{self.said}", *((self.said,) if self.named else ()))


class Capturer:
    """The pictures one walk keeps of its screens under its variants.

    `look` is a look at a screen come to rest; `observe(notices, limit)` is the walk's own
    look, which may wait up to `limit` seconds and notices when the app was left. `counts`
    is where the tallies are kept for the run's record."""

    def __init__(self, variants: tuple[Variant, ...], profile: PlatformProfile,
                 look: Callable[[], Observation],
                 observe: Callable[[list[str], float], Observation],
                 counts: Callable[[], dict[str, Any]]) -> None:
        self._variants = variants
        self._profile = profile
        self._look = look
        self._observe = observe
        self._counts = counts
        # each frame, and the variants it has a picture under (or will not get one)
        self._captured: dict[str, set[str]] = {}
        self._failed: Counter[str] = Counter()      # per variant: could not be shown
        self._fragile: set[str] = set()             # moves that open what does not survive
                                                    # a switch of setting (`LastMove.keys`)
        # what a switch took off the top of a screen, leaving the screen beneath (a find
        # bar on an article): its ids, and the ids of the screen it lay on
        self._overlays: list[tuple[frozenset[str], frozenset[str]]] = []
        # the screen just captured: its frame, and under each variant what was seen
        self._shots: tuple[str, Shots] = ("", {})

    def wanted(self, frame: str) -> list[Variant]:
        """The variants this frame has no picture under yet. One that the phone has
        failed to show `CAPTURE_TRIES` times is not tried again in this walk."""
        have = self._captured.get(frame, set())
        return [v for v in self._variants or ()
                if v.name not in have and self._failed[v.name] < CAPTURE_TRIES]

    def take(self) -> tuple[str, Shots]:
        """The pictures waiting for the step being logged, and their frame; then none."""
        shots, self._shots = self._shots, ("", {})
        return shots

    def capture(self, obs: Observation, came_by: LastMove | None,
                notices: list[str]) -> Observation:
        """Keep a picture of this screen under every variant it lacks (see the module's
        own words), and return the screen as it is once the phone is put back."""
        frame = self._profile.frame_of(obs.elements)
        wanted = self.wanted(frame)
        have = self._captured.setdefault(frame, set())
        counts = self._counts()
        if self._skipped(obs, came_by):
            have.update(v.name for v in wanted)
            counts["not_tried"] = counts.get("not_tried", 0) + 1
            return obs
        taken = self._shoot(obs, wanted, have, counts)
        self._keep(frame, taken)
        back = self._observe(notices, RESTORED_SETTLE_S)
        if not self._profile.same_frame(back.elements, obs.elements):
            self._learn_closed(obs, back, came_by)
            counts["closed"] = counts.get("closed", 0) + 1
            notices.append(CLOSED)
        return back

    def _skipped(self, obs: Observation, came_by: LastMove | None) -> bool:
        """What the move opened did not survive a switch before: it is not tried again."""
        return ((came_by is not None and bool(self._fragile.intersection(came_by.keys())))
                or self._on_overlay(obs))

    def _shoot(self, obs: Observation, wanted: list[Variant], have: set[str],
               counts: dict[str, Any]) -> Shots:
        """Show the screen under each variant in turn and look; stop at the first that
        shows another screen."""
        taken: Shots = {}
        for variant in wanted:
            tally = counts.setdefault(variant.name, {"taken": 0, "lost": 0})
            try:
                with variant.shown():
                    seen = self._look()
            except NotRestoredError:
                raise
            except DeviceError as err:
                self._failed[variant.name] += 1
                tally["failed"] = tally.get("failed", 0) + 1
                log.warning("could not show a screen as %s: %s", variant.name, err)
                continue
            have.add(variant.name)
            same = self._profile.same_frame(seen.elements, obs.elements)
            tally["taken" if same else "lost"] += 1
            taken[variant.name] = (seen, same)
            if not same:                         # the screen is gone: the rest would be of
                have.update(v.name for v in wanted)      # another screen
                break
        return taken

    def _keep(self, frame: str, taken: Shots) -> None:
        """Hold the pictures for the next step. They are of the screen as it was before the
        phone was switched: saved with its frame, whatever the screen has become since."""
        waiting, _ = self._shots
        if waiting and waiting != frame:
            # pictures of another screen that no step has kept yet are dropped here, so
            # that screen is taken again the next time it is seen
            self._captured.pop(waiting, None)
        self._shots = (frame, taken)

    def _learn_closed(self, before: Observation, back: Observation,
                      came_by: LastMove | None) -> None:
        """The switch closed what the last move opened: that move is not captured after
        again, and when the app is back on the screen the move was made on, it opened
        something on top, known from now on by its own ids."""
        if came_by is None:
            return
        keys = came_by.keys()
        over = self._profile.same_frame(back.elements, came_by.made_on)
        self._fragile.update(keys if over else keys[:1])
        if over:
            self._learn_overlay(before, back)

    def _learn_overlay(self, before: Observation, after: Observation) -> None:
        """Remember what was on top by its own ids (those the screen beneath does not
        have), with the screen beneath. A find bar may hide part of that screen (its
        toolbar) while it is open."""
        ids, beneath = self._profile.own_ids(before.elements), self._profile.own_ids(
            after.elements)
        if over := ids - beneath:
            self._overlays.append((over, beneath))

    def _on_overlay(self, obs: Observation) -> bool:
        """Is this screen, by its ids, what a switch closed before: all of what was on
        top, and otherwise (nearly) only ids of the screen it lay on? A find bar stays open
        over several moves, each of which makes a new frame; a menu that is a window of its
        own has no other ids at all."""
        ids = self._profile.own_ids(obs.elements)
        for over, beneath in self._overlays:
            rest = ids - over
            if over <= ids and (not rest or len(rest & beneath) / len(rest) >= SAME_FRAME):
                return True
        return False
