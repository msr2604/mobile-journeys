"""One saved walk of one journey, put together as a module's input (`Walked`).

A walk saves, for every move, the screenshot, the screen's elements and the control that
was used. This turns those steps into the `Step`s a module judges: as the walk saw each
screen, or, for a way of seeing captured along the walk (dark mode, larger text, another
language), each screen as that way showed it.
"""

import re
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from a11y_lens.module import Step, Walked
from journey_core.imaging import LIGHT, theme_of
from journey_core.platform import ANDROID, PlatformProfile
from journey_core.screen import Observation, kind_of
from journey_core.workspace import RunSpace
from journey_walker.explore import missing_from, read_probe, read_steps, read_tree

from journey.builder.runs import read_json, steps_of, tree_of

DARK = "dark"                # a captured way of seeing whose pictures code can check
# Ways of seeing that are kept by a probe and not as pictures: they are read on the walk's
# own screens. Every other way has pictures of its own, and without them nothing to judge.
NO_PICTURES = ("motion",)
# Runs made before a step kept what it typed say it only in the step's words:
# `type "Jupiter" in "Search Wikipedia" and search`. Those words cut a long text short, so
# a text that fills them to the limit is not trusted.
TYPED = re.compile(r'type "(.*)" in ')
WORDS_LIMIT = 40


@dataclass(frozen=True, slots=True)
class Material:
    """One journey's saved walk, and where it came from."""

    walked: Walked
    run: str                     # the run's id
    usable: bool                 # it saved the screens, so modules have something to judge
    folder: Path | None = None   # the run's folder


def from_steps(run: RunSpace, walk: str, journey: dict[str, Any], ended: dict[str, Any],
               steps: list[dict[str, Any]], variant: str = "", lean: bool = False,
               platform: PlatformProfile = ANDROID) -> Material:
    """`variant`: read each step's screen as the walk captured it that way ("dark"), not
    as the walk itself saw it. A way that keeps no pictures of its own (what moved, found
    by a probe) reads the walk's own screens. When no screen of the journey was captured
    that way (the phone could not show it), the material has no screens and is not usable."""
    probed = {} if lean else _probed(run)
    own = bool(variant) and variant not in NO_PICTURES   # it has pictures of its own
    shown = _shown(run, variant, lean, platform) if own else {}
    out = [_as_shown(run, s, variant, shown, probed, lean, platform) if own
           else _as_walked(run, s, probed, lean) for s in steps]
    wanted, seen = ("", "") if own else _theme(run)
    if own and variant == DARK:
        wanted = DARK
        if not lean:
            seen, out = _in_dark(out)
    walked = Walked(
        id=journey["id"], name=journey.get("name", journey["id"]),
        goal=journey.get("goal", ""), done_when=journey.get("done_when", ""),
        steps=tuple(out), ended=ended.get("status", ""),
        outcome=ended.get("check") or ended.get("outcome", ""),
        stopped_by=ended.get("stopped_by", ""), walk=walk,
        theme=wanted, theme_seen=seen, captured=bool(variant))
    return Material(walked, run.root.name, any(step.screen is not None for step in out),
                    run.root)


def _as_walked(run: RunSpace, s: dict[str, Any], probed: dict[str, dict[str, Any]],
               lean: bool) -> Step:
    """One step as the walk itself saw it, with what it did."""
    screen = tree_of(run, s.get("tree", ""), lean)
    shot = run.root / s["shot"] if s.get("shot") else None
    return Step(
        name=s.get("screen", ""), screen=screen,
        picture=shot.read_bytes if shot is not None and shot.exists() else None,
        kind=s.get("kind", ""), target=int(s.get("target", -1)),
        action=str(s.get("action", "")), done=bool(s.get("done")),
        text=typed(s), submit=submitted(s), direction=direction(s),
        replayed=bool(s.get("replayed")), probed=_probes(run, s, screen, probed, lean))


def _as_shown(run: RunSpace, s: dict[str, Any], variant: str,
              shown: dict[str, dict[str, str]], probed: dict[str, dict[str, Any]],
              lean: bool, platform: PlatformProfile) -> Step:
    """One step with its screen as `variant` showed it. A screen with no picture kept this
    way has nothing to judge here: the light screen is never put in its place."""
    light = tree_of(run, s.get("tree", ""), lean)
    files = shown.get(platform.frame_of(light.elements)) if light is not None else None
    screen = tree_of(run, files["tree"], lean) if files else None
    shot = run.root / files["shot"] if files else None
    return Step(
        # the picture may be from another step on the same kind of screen (another product's
        # page): a finding must name the screen it was seen on
        name=(files or {}).get("screen") or s.get("screen", ""), screen=screen,
        picture=shot.read_bytes if shot is not None and shot.exists() else None,
        kind=s.get("kind", ""), action=str(s.get("action", "")),
        done=bool(s.get("done")), replayed=bool(s.get("replayed")),
        probed=_probes(run, s, light, probed, lean),
        missing="" if lean else _missing(light, screen, s, variant, platform))


def _probes(run: RunSpace, s: dict[str, Any], screen: Observation | None,
            probed: dict[str, dict[str, Any]], lean: bool) -> dict[str, Any]:
    """What the walk's probes found at this step. A step that was watched has its own
    record, and keeps it: a message that came and went is of that moment. A step that was
    not takes what was found the first time this kind of screen was watched, which may be
    in an earlier journey."""
    if lean:
        return {}
    own = read_probe(run, s.get("probe", ""))
    if own or screen is None:
        return own
    return probed.get(kind_of(screen.elements), {})


def _theme(run: RunSpace) -> tuple[str, str]:
    """The theme a walk asked for and the one it saw, as the walk recorded them."""
    theme = (read_json(run.meta).get("extra") or {}).get("theme") or {}
    return str(theme.get("wanted", "")), str(theme.get("seen", ""))


def _shown(run: RunSpace, variant: str, lean: bool = False, platform: PlatformProfile = ANDROID
           ) -> dict[str, dict[str, str]]:
    """The files of each screen (by its frame) as `variant` showed it. A screen is
    captured the first time a journey reaches it, which may be in another journey's steps."""
    found: dict[str, dict[str, str]] = {}
    for s in steps_of(run, lean):
        files = (s.get("variants") or {}).get(variant)
        if not files or files.get("same") is False:
            continue                             # it showed another screen: not this one's
        frame = files.get("frame") or ""
        if not frame:                            # saved before pictures named their frame
            tree = tree_of(run, s.get("tree", ""), lean)
            frame = platform.frame_of(tree.elements) if tree is not None else ""
        if frame:
            found.setdefault(frame, {**files, "screen": str(s.get("screen", ""))})
    return found


def _in_dark(steps: list[Step]) -> tuple[str, list[Step]]:
    """The theme most of the pictures kept in dark mode plainly show ("light" or "dark";
    "" when none plainly shows either), and the steps to judge as dark. It is measured
    from the pictures: an app that keeps a theme of its own stays light when the phone
    goes dark, and light pictures must not be judged as dark ones. So where most went
    dark, a screen that still came out light (a welcome screen that is light in every
    theme) has no dark picture: it is left out, not judged again as if it were dark."""
    themes = [theme_of(step.picture()) if step.picture is not None else "" for step in steps]
    counted = Counter(theme for theme in themes if theme)
    seen = counted.most_common(1)[0][0] if counted else ""
    if seen == DARK:
        steps = [replace(step, screen=None, picture=None) if theme == LIGHT else step
                 for step, theme in zip(steps, themes, strict=True)]
    return seen, steps


def _missing(light: Observation | None, shown: Observation | None, step: dict[str, Any],
             variant: str, platform: PlatformProfile) -> str:
    """The name of the control this move used, when the same screen seen another way
    (`shown`) does not have it. "" when it is there, and "" when that cannot be told.
    Only a picture taken at this very move is of the screen the move was made on: a later
    move on the same screen may use something that was scrolled to since."""
    own = (step.get("variants") or {}).get(variant)
    if not own or own.get("same") is False or light is None or shown is None:
        return ""
    return missing_from(light, int(step.get("target", -1)), shown, platform)


def typed(step: dict[str, Any]) -> str:
    """What a step typed: kept with the step, or, in a run from before that, read from
    its words when they did not cut it short."""
    if "text" in step or step.get("kind") != "type":
        return str(step.get("text", ""))
    found = TYPED.match(str(step.get("action", "")))
    text = found.group(1) if found else ""
    return text if len(text) < WORDS_LIMIT else ""


def submitted(step: dict[str, Any]) -> bool:
    """Whether a step that typed also pressed Enter."""
    if "submit" in step:
        return bool(step["submit"])
    return step.get("kind") == "type" and str(step.get("action", "")).endswith(" and search")


def direction(step: dict[str, Any]) -> str:
    """Which way a step scrolled ("" for a step that did not scroll)."""
    if "direction" in step or step.get("kind") != "scroll":
        return str(step.get("direction", ""))
    return str(step.get("action", "")).rsplit(" ", 1)[-1]


def _probed(run: RunSpace) -> dict[str, dict[str, Any]]:
    """What the walk's probes found the first time each kind of screen was watched, for
    the steps that were not watched themselves (`_probes`). A probe runs the first time a
    kind of screen is seen, which may be before the journey that later shows it."""
    found: dict[str, dict[str, Any]] = {}
    for s in read_steps(run):
        data = read_probe(run, s.get("probe", ""))
        tree = read_tree(run, s.get("tree", "")) if data else None
        if tree is not None:
            found.setdefault(kind_of(tree.elements), data)
    return found

