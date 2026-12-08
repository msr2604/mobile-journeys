"""Which walks a build needs, and which of them it has to make.

The light walk comes first: every other way of seeing a journey follows its route. A
walk is made again when none is saved, or when the one saved is out of date
(`out_of_date`): older than the journey's light walk, whatever its kind. The same rule
says which results are out of date (`journey.builder.results.mark_judged_on`), so a build
that may walk always clears what it warns about.
"""

from collections.abc import Sequence
from typing import Any, Protocol

from a11y_lens.module import LIGHT, Module
from journey_core.platform import ANDROID, PlatformProfile
from journey_core.workspace import AppSpace

from journey.builder.saved import material
from journey.builder.steps import Material


class Picked(Protocol):
    """One module and the walk it is to judge (a11y_lens.modules.Pick is one)."""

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


def cut_off(found: Material) -> bool:
    """The walk was cut off before it got to an end: stopped by a person, or never got to
    the journey (the plan's limit). Such a walk is made again. One that ran out of moves
    did get to an end of its own: making it again would most likely end the same way."""
    return not found.walked.finished and found.walked.stopped_by != "out_of_moves"


def current(space: AppSpace, walk: str, journey: dict[str, Any],
            platform: PlatformProfile = ANDROID) -> bool:
    """A usable walk of this kind is saved for the journey, it was not cut off (`cut_off`),
    and it is not out of date (`out_of_date`): a walk of any kind made before the journey's
    light walk was made again (pictures kept along an older route, a walk by ear, a walk
    under a setting left over from before second passes) is made again."""
    found = material(space, walk, journey, platform=platform)
    if not usable(found) or found is None or cut_off(found):
        return False
    light = found if walk == LIGHT else material(space, LIGHT, journey, lean=True,
                                                 platform=platform)
    return not out_of_date(found.run, found.run, light.run if light is not None else "")


WALKED_AGAIN = "the journey was walked again since"
NEWER_OF_ITS_KIND = "a newer walk of this kind is saved"
OTHER_OF_ITS_KIND = "another walk of this kind is now the one to judge"


def out_of_date(run: str, newest: str, light: str) -> str:
    """Why the walk run `run` of a journey is no longer the one to judge ("" when it still
    is). `newest`: the run that would be picked for its kind now (`material`); `light`: the
    journey's light walk ("" when there is none). Run ids sort by time.

    The one rule both a build (`current`: which walks to make again) and the results
    (`mark_judged_on`: which results to call out of date) go by, so the two cannot
    disagree: a walk of any kind made before the journey's light walk is out of date, and so
    is one with a newer walk of its kind saved."""
    if run and light and run < light:
        return WALKED_AGAIN
    if newest and newest != run:             # an older whole walk, where this one was cut off
        return NEWER_OF_ITS_KIND if newest > run else OTHER_OF_ITS_KIND
    return ""
