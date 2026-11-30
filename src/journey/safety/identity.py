"""What a control is, said without its words.

A walk that follows the moves of an earlier walk (journey.explore.replay) has to find "the
same control" on a screen whose words may have changed. So a control is named by what
stays the same:

- a control with an id of its own: by that id
- a control with no id that holds a text with an id (a row around a titled item): by the
  text's id
- a control with no id anywhere: by the screen it is on (its frame: the ids the app gave
  its own controls, so a list of results is the same list whatever was searched for),
  the smallest part of that screen with an id that it sits in, its kind, and whether it
  is a row of a list (any row of that list then matches: rows are one kind of thing)
  or, outside a list, its position among its like. With no part with an id around it
  (a dialog drawn without ids), the whole screen is that part

A control whose own id is one of the system's shared ids is never named:
"android:id/button1" is the yes-button of every dialog. Which ids those are, and which
are the app's own, the platform profile says (journey.platform).
"""

from journey.platform import ANDROID, PlatformProfile
from journey.screen import Element, Observation

# The part a control sits in when nothing around it has an id of the app's own: the whole
# screen. Such a control is told apart only by its screen and its place, so whoever finds
# it again by this name checks its words too (journey.explore.replay: `locate`).
SCREEN_ONLY = "(screen)"


def receiver(obs: Observation, x: int, y: int) -> Element | None:
    """The control that takes a touch at (x, y): the smallest thing there that can be
    tapped or typed into, or else the smallest named thing."""
    under = [e for e in obs.elements if e.area > 0 and e.contains(x, y)]
    takes = [e for e in under if e.clickable or e.long_clickable or e.editable]
    named = [e for e in under if e.label.strip() or e.resource_id]
    return min(takes or named, key=lambda e: e.area, default=None)


def own_id(el: Element | None, platform: PlatformProfile = ANDROID) -> str:
    """The control's own id, or "" when it has none or only one that every app shares."""
    if el is None or not el.resource_id or platform.is_shared_id(el.resource_id):
        return ""
    return el.resource_id


def identity(obs: Observation, x: int, y: int, platform: PlatformProfile = ANDROID) -> str:
    """What the control at (x, y) is, said without its words ("" when it cannot be said)."""
    control = receiver(obs, x, y)
    if control is None or platform.is_shared_id(control.resource_id):
        return ""                                # nothing there, or an id every app shares
    if own_id(control, platform):
        return control.resource_id
    # the smallest part with an id that it sits in; of two the same size (one panel laid
    # over another, in an order that changes from one look to the next), always the same
    # one: the first by its id
    home = min((e for e in obs.elements
                if e.area > 0 and e.contains(x, y) and own_id(e, platform)),
               key=lambda e: (e.area, e.resource_id), default=None)
    if home is not None and home.area <= control.area:
        return f"{home.resource_id}@"            # a text with an id, inside the control
    # no id of its own: where it sits, and on which screen. Without the screen, the second
    # plain button of one screen would be the second plain button of every screen. The
    # screen is told by its frame, not by everything on it: a list of results is the same
    # list whatever was searched for. With no id of the app's own around it at all (a
    # dialog drawn without ids), the screen alone is the part it sits in: SCREEN_ONLY
    place = (f"{platform.frame_of(obs.elements)}|"
             f"{home.resource_id if home is not None else SCREEN_ONLY}>{control.kind}")
    if control.in_list:
        return f"{place}>row"
    like = sorted((e for e in obs.elements
                   if e.area > 0 and not e.resource_id and not e.in_list
                   and (e.clickable or e.long_clickable or e.editable)
                   and e.cls == control.cls
                   and (home is None or home.contains(*e.center))),
                  key=lambda e: (e.bounds[1], e.bounds[0]))
    return f"{place}>{like.index(control) if control in like else 0}"
