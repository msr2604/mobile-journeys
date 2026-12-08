"""Which saved walk of a journey a module judges.

A journey may have been walked several times, in several places: the ordinary run that
walked it, a light walk made for the modules, a walk of its own under `walks/<walk>/` (by
ear), and pictures kept of each screen another way along the light walk's route (dark
mode, larger text, another language, what moved). `material` picks one.
"""

from collections.abc import Callable, Sequence
from typing import Any

from a11y_lens.module import LIGHT
from journey_core.book import read_book, write_json
from journey_core.platform import ANDROID, PlatformProfile
from journey_core.workspace import AppSpace, RunSpace

from journey.builder.runs import read_json, runs_of, steps_of
from journey.builder.steps import Material, from_steps

CAPTURED = "captured"        # in a run's record: the ways of seeing its walk captured


def material(space: AppSpace, walk: str, journey: dict[str, Any],
             lean: bool = False, platform: PlatformProfile = ANDROID) -> Material | None:
    """The newest saved walk of `journey` of the kind `walk`, or None when there is none.

    The light walk is the ordinary run that walked the journey, or a newer light walk made
    for the modules. Every other way of seeing a journey is either a walk of its own under
    `walks/<walk>/` (by ear), or what was captured of each screen that way along the light
    walk's route (dark mode, larger text, another language, what moved).

    A capture, when there is one, always wins over a walk under `walks/<walk>/`: dark mode,
    larger text and the rest are no longer walked, so such a walk is left over from before
    and was not made along the route the modules compare with. It is used only where no
    capture of that way of seeing exists at all.

    `lean`: only to learn which walk would be picked (`.run`): what the walk's probes found
    and the theme its pictures show are left out, which is most of the time it takes.
    `platform`: the one the walk was made on (how a screen's frame is told)."""
    found = _from_scratch(space.walk(walk), walk, journey, lean, platform)
    if walk != LIGHT:
        captured = _from_capture(space, walk, journey, lean, platform)
        return captured if captured is not None else found
    ordinary = _from_run(space, walk, journey, lean, platform)
    if ordinary is None:
        return found
    # a newer light walk made for the modules replaces the ordinary run's only when it is a
    # whole walk: one that was stopped halfway must not stand in for a finished one
    if found is not None and found.run > ordinary.run and found.usable \
            and found.walked.finished:
        return found
    return ordinary


def save_walk(run: RunSpace, walked: dict[str, Any]) -> None:
    """Keep how each journey of a scratch walk ended, next to the run's screens."""
    write_json(run.walk_ended, {"journeys": {
        j["id"]: {k: j.get(k, "") for k in ("status", "outcome", "check", "stopped_by")}
        for j in walked.get("journeys", [])}})


def _journey_steps(run: RunSpace, journey: dict[str, Any], lean: bool) -> list[dict[str, Any]]:
    return [s for s in steps_of(run, lean) if s.get("journey_id") == journey["id"]]


def _from_capture(space: AppSpace, walk: str, journey: dict[str, Any],
                  lean: bool = False, platform: PlatformProfile = ANDROID) -> Material | None:
    """The journey seen another way, from pictures kept of each of its screens: the same
    steps, each with the screen as that way showed it. They are kept by the second pass
    along the saved route (`walks/capture/`), or by a light walk that was asked to capture
    as it went: whichever is newer. None when neither captured this way."""
    passes = []
    for run in runs_of(space.captures):          # newest first
        steps = _journey_steps(run, journey, lean)
        ended = read_json(run.walk_ended).get("journeys", {}).get(journey["id"])
        if steps and ended is not None and _captured(run, walk):
            passes.append(lambda run=run, ended=ended, steps=steps: from_steps(
                run, walk, journey, ended, steps, variant=walk, lean=lean, platform=platform))
    found = _newest_whole(passes)
    light = material(space, LIGHT, journey, lean, platform)
    if light is not None and light.folder is not None and (found is None or light.run > found.run):
        run = RunSpace(light.folder)
        steps = _journey_steps(run, journey, lean)
        if steps and _captured(run, walk):
            ended = {"status": light.walked.ended, "outcome": light.walked.outcome,
                     "stopped_by": light.walked.stopped_by}
            found = from_steps(run, walk, journey, ended, steps, variant=walk, lean=lean,
                               platform=platform)
    return found


def _captured(run: RunSpace, walk: str) -> bool:
    return walk in ((read_json(run.meta).get("extra") or {}).get(CAPTURED) or ())


def _from_run(space: AppSpace, walk: str, journey: dict[str, Any],
              lean: bool = False, platform: PlatformProfile = ANDROID) -> Material | None:
    """From the ordinary run that walked this journey (the list says which)."""
    if journey.get("run_id"):                    # the list says which run walked it:
        named = space.run(journey["run_id"])     # if that run is gone, no other run's steps
        runs = [named] if named.root.is_dir() else []    # may borrow its status
    else:
        runs = runs_of(space)                    # a list from before runs were named
    for run in runs:
        steps = _journey_steps(run, journey, lean)
        if steps:
            return from_steps(run, walk, journey, journey, steps, lean=lean, platform=platform)
    return None


def _from_scratch(scratch: AppSpace, walk: str, journey: dict[str, Any],
                  lean: bool = False, platform: PlatformProfile = ANDROID) -> Material | None:
    """From the newest walk under `walks/<walk>/` that walked this journey. How it ended is
    kept with the run (`walk.json`); the scratch list only knows the latest walk."""
    listed = {j["id"]: j for j in (read_book(scratch) or {}).get("journeys", [])}
    walks = []
    for run in runs_of(scratch):
        ended = read_json(run.walk_ended).get("journeys", listed).get(journey["id"])
        steps = _journey_steps(run, journey, lean)
        if ended is not None and steps:
            walks.append(lambda run=run, ended=ended, steps=steps: from_steps(
                run, walk, journey, ended, steps, lean=lean, platform=platform))
    return _newest_whole(walks)


def _newest_whole(newest_first: Sequence[Callable[[], Material]]) -> Material | None:
    """The newest of these walks that is whole: it got to an end and kept its screens. A
    walk a person stopped halfway must not hide the finished one made before it. One that
    ran out of moves did get to an end: it is the newest attempt, and an older walk must
    not stand in for it (that walk would be out of date, and made again on every build).
    When none is whole, the newest of all (it says why there is nothing to judge)."""
    first: Material | None = None
    for read in newest_first:
        found = read()
        if found.usable and (found.walked.finished
                             or found.walked.stopped_by == "out_of_moves"):
            return found
        first = first or found
    return first
