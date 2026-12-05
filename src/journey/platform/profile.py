"""What differs from one phone platform to the next, as plain data.

The rest of journey reasons about screens in general: a control, its id, a dialog, a
list that scrolls. What those look like on Android or on iOS (how an id the app gave its
own control is written, which packages belong to the system, what a dialog's frame is
called) lives here, one `PlatformProfile` per platform, so that generic code never
spells out one platform's names.

A UI toolkit (Jetpack Compose, XML Views, SwiftUI, UIKit...) has its own habits on top of
its platform's. Those that matter to reading a screen are a `Toolkit` each, listed by the
platform it runs on.

Depends on: journey.screen only.
"""

import re
from dataclasses import dataclass

from journey.screen import Element, frame_of, own_ids, same_frame

Elements = list[Element] | tuple[Element, ...]
Roles = tuple[tuple[str, tuple[str, ...]], ...]


@dataclass(frozen=True, slots=True)
class Toolkit:
    """One UI toolkit's habits that change how its screens read."""

    name: str                                    # "Jetpack Compose"
    # It often wraps an item in an outer box of the same size that also says it can be
    # pressed; the item inside is the real one (screen reader: one stop, not two).
    same_size_wrapper: bool = False


@dataclass(frozen=True, slots=True)
class PlatformProfile:
    """What one platform calls the things journey reasons about."""

    name: str                                    # "android", "ios"
    label: str                                   # "Android", "iOS"

    # ---- ids -------------------------------------------------------------------------
    own_id_mark: str                             # in every id the app gave its own control
    #                                              ("" when any id is the app's own)
    id_prefix_end: str                           # what ends the part of an id before its
    #                                              short name ("" when ids have none)
    shared_id_prefix: str                        # ids every app shares ("" for none)

    # ---- the system around the app ---------------------------------------------------
    system_ui: frozenset[str]                    # packages of the system's own UI
    permission_packages: frozenset[str]          # packages that ask for a permission
    dialog_ids: tuple[str, ...]                  # short ids of a dialog's own frame
    has_back_button: bool                        # the system has a back button of its own
    back_action: str                             # what the agent's "back" is, in its words

    # ---- kinds of control, by the words of their class -------------------------------
    scrollers: tuple[str, ...]                   # a scrolling container's kind ends so
    roles: Roles                                 # role -> words of a class that has it
    edit_kinds: tuple[str, ...]                  # a class with one of these is a text field
    kind_tails: tuple[str, ...]                  # what may follow a role's word in a class
    content_kinds: tuple[str, ...]               # a view that shows a web page inside the
    #                                              app (a web view)

    # ---- layers drawn over a screen --------------------------------------------------
    layer_ids: frozenset[str]                    # short ids of an open sheet or dialog
    drawer_kinds: tuple[str, ...]                # a layout that holds a sliding drawer
    drawer_panel_kinds: tuple[str, ...]          # a drawer's own panel
    drawer_id_words: tuple[str, ...]             # in the id of a drawer's panel
    underlined_fields: bool                      # text fields draw a line under their text

    # ---- sizes -----------------------------------------------------------------------
    touch_target: int                            # points: a control smaller than this
    #                                              is noted as tight
    typical_width: int                           # points across a typical phone's shorter
    #                                              side: the guess when the density is unknown

    toolkits: tuple[Toolkit, ...] = ()           # the toolkits its apps are built with
    map_names: tuple[str, ...] = ()              # what a view that draws a map calls itself
    #                                              ("Google Map"): its pins are its children
    not_text_kinds: tuple[str, ...] = ()         # a class ending so draws a bar or a picture:
    #                                              its text is a value or a description, never
    #                                              letters on the screen

    # ---- what generic code asks ------------------------------------------------------
    def is_own_id(self, resource_id: str) -> bool:
        """An id the app itself gave a control (not one a web page inside it has)."""
        if not self.own_id_mark:
            return bool(resource_id)
        return self.own_id_mark in resource_id

    def is_shared_id(self, resource_id: str) -> bool:
        """An id every app shares ("android:id/button1"): it says nothing about what is
        pressed."""
        return bool(self.shared_id_prefix) and resource_id.startswith(self.shared_id_prefix)

    def short_id(self, resource_id: str) -> str:
        """An id without the part that says whose it is: "org.wikipedia:id/search" ->
        "search"."""
        if not self.id_prefix_end:
            return resource_id
        return resource_id.rsplit(self.id_prefix_end, maxsplit=1)[-1]

    def id_words(self, resource_id: str) -> str:
        """The words of an id, as a person would read them: "btnPublish" -> "btn Publish",
        "save_changes" -> "save changes"."""
        return re.sub(r"([a-z])([A-Z])", r"\1 \2", self.short_id(resource_id)).replace("_", " ")

    def is_scroller(self, e: Element) -> bool:
        """A scrolling container (a list, a pager, a scroll view), even one whose content
        fits and that cannot scroll right now."""
        return e.scrollable or e.kind.endswith(self.scrollers)

    def is_map(self, e: Element) -> bool:
        """A view that draws a map, whose pins are where they are because of what they
        mark."""
        return bool(e.desc) and e.desc in self.map_names

    def units_per_pixel(self, size: tuple[int, int],
                        known: float | None = None) -> tuple[float, bool]:
        """How many points (dp on Android) one pixel is on a screen `size` pixels across,
        and whether that is a guess. `known` is what the device reported; without it the
        screen's shorter side is taken to be a typical phone's width, whichever way it is
        held (right to within a few points on phones, too large on tablets)."""
        if known:
            return known, False
        short = min(size)
        return (self.typical_width / short if short > 0 else 1.0), True

    def wraps_same_size(self) -> bool:
        """One of its toolkits wraps an item in an outer box of the same size."""
        return any(t.same_size_wrapper for t in self.toolkits)

    def own_ids(self, elements: Elements) -> frozenset[str]:
        """The ids the app itself gave the controls on a screen (see screen.own_ids)."""
        return own_ids(elements, self.is_own_id)

    def frame_of(self, elements: Elements) -> str:
        """A fingerprint of the app's own frame of a screen (see screen.frame_of)."""
        return frame_of(elements, self.is_own_id)

    def same_frame(self, a: Elements, b: Elements) -> bool:
        """Do two looks show the same screen (see screen.same_frame)?"""
        return same_frame(a, b, self.is_own_id)
