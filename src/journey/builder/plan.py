"""Which walks a build needs, and which of them it has to make.

The light walk comes first: every other way of seeing a journey follows its route. A
walk is made again when none is saved, or when the pictures kept along the route are
older than the journey's light walk.
"""

from collections.abc import Sequence
from typing import Any, Protocol

from journey.builder.saved import material
from journey.builder.steps import Material
from journey.module import LIGHT, Module
from journey.platform import ANDROID, PlatformProfile
from journey.workspace import AppSpace


class Picked(Protocol):
    """One module and the walk it is to judge (journey.modules.Pick is one)."""

    @property
    def module(self) -> Module: ...
    @property
    def walk(self) -> str: ...
    @property
    def key(self) -> str: ...
    @property
    def label(self) -> str: ...
    @property
    def options(self) -> dict[str, str]: ...


def walks_needed(picked: Sequence[Picked]) -> list[str]:
    """The walks the picked modules judge, the light walk first when any needs it."""
    walks = list(dict.fromkeys(p.walk for p in picked))
    if LIGHT in walks or any(p.module.reference for p in picked):
        walks = [LIGHT, *(w for w in walks if w != LIGHT)]
    return walks


def walks_to_make(space: AppSpace, walks: Sequence[str], journeys: list[dict[str, Any]],
                  rewalk: bool, platform: PlatformProfile = ANDROID) -> list[str]:
    """The walks a build is about to make, in the order it makes them: each needed walk
    that some journey lacks, and the light walk before the first one that follows it."""
    made: list[str] = []
    for walk in walks:
        missing = [j for j in journeys if rewalk or not current(space, walk, j, platform)]
        if not missing:
            continue
        if walk != LIGHT and LIGHT not in made and any(
                not usable(material(space, LIGHT, j, platform=platform)) for j in missing):
            made.append(LIGHT)
        made.append(walk)
    return made


def usable(found: Material | None) -> bool:
    """A walk is saved and it kept its screens."""
    return found is not None and found.usable


def current(space: AppSpace, walk: str, journey: dict[str, Any],
            platform: PlatformProfile = ANDROID) -> bool:
    """A usable walk of this kind is saved for the journey, and when it is pictures a
    second pass kept, they are not older than the journey's light walk: pictures taken
    along an older route are taken again (as `mark_judged_on` calls them out of date)."""
    found = material(space, walk, journey, platform=platform)
    if not usable(found) or found is None:
        return False
    if walk == LIGHT or not found.walked.captured:
        return True
    light = material(space, LIGHT, journey, lean=True, platform=platform)
    return not older_than_light(found.run, light.run if light is not None else "")


def older_than_light(run: str, light: str) -> bool:
    """The run `run` was made before the journey's light walk `light` (run ids sort by
    time; "" when there is none)."""
    return bool(run) and bool(light) and run < light
