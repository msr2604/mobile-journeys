"""The build itself: make the walks that are missing, hand each picked module its walk,
and file what it says. Also one module on one screenshot from anywhere.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Protocol

from a11y_lens.module import LIGHT, UNKNOWN, Module, Result, Shot, Tools, Walked, not_checked
from journey_core.book import check_ids
from journey_core.errors import ConfigError
from journey_core.platform import PlatformProfile
from journey_core.screen import Observation, screen_from_dict
from journey_core.workspace import AppSpace

from journey.builder.findings import Rules
from journey.builder.plan import Picked, current, usable, walks_needed, walks_to_make
from journey.builder.results import now, one_at_a_time, read_results, save
from journey.builder.saved import material
from journey.builder.steps import Material

Say = Callable[[str], None]
# Makes the walk named by the first argument for the journeys named by the second, and
# saves it under the app's `walks/<walk>/`. The third argument is the light walk of each of
# those journeys, where one is saved: a later walk may follow its moves instead of deciding
# them again, and a walk in another language may press only what it pressed. Returns, for
# each journey it did not walk, why.
Walker = Callable[[str, Sequence[str], Mapping[str, Walked]], Mapping[str, str]]
Key = tuple[str, str]                    # a walk and a journey's id
# per walk: the journeys it was asked to make, and the run each had of it before
Asked = dict[str, tuple[list[dict[str, Any]], dict[str, str]]]


class Watch(Protocol):
    """Whoever wants to know how far a build is (journey.activity, through the pipeline)."""

    def plan(self, walks: Sequence[str], journeys: int) -> None:
        """The walks that will be made, in order, and how many journeys are judged."""
        ...

    def judging(self, done: int, total: int, journey: str, tally: str = "") -> None:
        """The walks are over: `done` of `total` journeys are judged; `journey` is next.
        `tally`: how many results so far were judged and how many kept ("" before any)."""
        ...


class Unwatched:
    def plan(self, walks: Sequence[str], journeys: int) -> None:
        pass

    def judging(self, done: int, total: int, journey: str, tally: str = "") -> None:
        pass


def journeys_of(book: dict[str, Any], journey_ids: Sequence[str] = ()) -> list[dict[str, Any]]:
    """The journeys to judge: the named ones, or every journey the walk completed."""
    wanted = set(journey_ids)
    listed = book.get("journeys", [])
    app = str(book.get("app", "APP"))
    check_ids((j["id"] for j in listed), wanted, app,
              hint=f"`journey status {app}` shows each journey's id")
    for j in listed:
        if j["id"] in wanted and j.get("status") in ("removed", "out_of_scope"):
            why = "was removed" if j["status"] == "removed" else "needs a signed-in account"
            raise ConfigError(f"{j['id']} is not judged: it {why}")
    chosen = [j for j in listed
              if (j["id"] in wanted if wanted else j.get("status") == "completed")]
    if not chosen:
        raise ConfigError("no journey to judge: none is completed yet, and none was named")
    return chosen


def build(space: AppSpace, book: dict[str, Any], picked: Sequence[Picked], rules: Rules,
          tools: Tools, journey_ids: Sequence[str] = (), walker: Walker | None = None,
          rewalk: bool = False, say: Say = lambda line: None,
          watch: Watch | None = None, rejudge: bool = False,
          should_stop: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """Run the picked modules on the named journeys (default: every completed journey).

    `rules`: every module's rules, for the scorecard. `walker`: makes a walk that is
    missing, or one older than the journey's light walk, of any kind (None: nothing is
    walked; modules whose walk is missing say "not checked", and a walk that is out of
    date is judged and its results said to be out of date).
    `rewalk`: make every needed walk again, even when one is saved (and so judge it again).
    A result that is still current is kept, not judged again (`still_current`);
    `rejudge`: judge every one again all the same. `watch` is told the plan and how far
    the judging is. `should_stop`: a person asked to stop (`journey stop`); asked between
    journeys, and what is judged so far is kept. Returns all results."""
    for p in picked:
        if p.module.judge is None:
            raise ConfigError(f"{p.module.key} judges single screenshots only: use "
                              f"`journey use {p.module.key} --png FILE`")
    with one_at_a_time(space):
        return _build(space, book, journeys_of(book, journey_ids), picked, rules, tools,
                      walker, rewalk, say, watch or Unwatched(), rejudge, should_stop)


def _build(space: AppSpace, book: dict[str, Any], journeys: list[dict[str, Any]],
           picked: Sequence[Picked], rules: Rules, tools: Tools, walker: Walker | None,
           rewalk: bool, say: Say, watch: Watch, rejudge: bool,
           should_stop: Callable[[], bool]) -> dict[str, Any]:
    walks = walks_needed(picked)
    platform = tools.platform
    watch.plan(walks_to_make(space, walks, journeys, rewalk, platform)
               if walker is not None else [], len(journeys))
    why_not: dict[Key, str] = {}
    asked = _make_walks(space, walks, journeys, walker, rewalk, platform, say, why_not)
    unreached: set[Key] = set()
    have = _gather(space, walks, journeys, asked, platform, why_not, unreached)
    return _judge_all(space, book, journeys, picked, rules, tools, have, why_not, unreached,
                      walker is not None, say, watch, rejudge, should_stop)


def _make_walks(space: AppSpace, walks: Sequence[str], journeys: list[dict[str, Any]],
                walker: Walker | None, rewalk: bool, platform: PlatformProfile, say: Say,
                why_not: dict[Key, str]) -> Asked:
    """Make each needed walk that some journey lacks (the light walk first: others build
    on it). Returns, per walk, the journeys it was asked for and the run each had before."""
    def found_for(walk: str, journey: dict[str, Any]) -> Material | None:
        return material(space, walk, journey, platform=platform)

    # the run each journey has of each walk before anything is walked: one walk can make
    # several of them at once (the light walk captures dark mode, larger text...)
    earlier = {(walk, j["id"]): found.run for walk in walks for j in journeys
               if (found := found_for(walk, j)) is not None}
    asked: Asked = {}
    for walk in walks:
        missing = [j for j in journeys if rewalk or not current(space, walk, j, platform)]
        before = {j["id"]: earlier[walk, j["id"]] for j in missing
                  if (walk, j["id"]) in earlier}
        if rewalk:                               # a walk made earlier in this build counts
            missing = [j for j in missing
                       if (found := found_for(walk, j)) is None
                       or not usable(found) or found.run == before.get(j["id"])]
        if missing and walker is not None:
            if walk != LIGHT:
                # a walk that sees a journey another way follows its light walk, so that
                # one is made first where there is none yet
                first = [j for j in missing if not usable(found_for(LIGHT, j))]
                light_why: Mapping[str, str] = {}
                if first:
                    say(f"walking {len(first)} journeys: {LIGHT}")
                    light_why = walker(LIGHT, [j["id"] for j in first], {})
            plain = {j["id"]: found.walked for j in missing
                     if usable(found := found_for(LIGHT, j)) and found is not None}
            say(f"walking {len(missing)} journeys: {walk}")
            for jid, why in walker(walk, [j["id"] for j in missing], plain).items():
                why_not[walk, jid] = why
            if walk != LIGHT:
                # a journey whose light walk did not get made says so, where its own
                # walk gave no reason of its own
                for jid, why in light_why.items():
                    why_not.setdefault((walk, jid), f"its {LIGHT} walk: {why}")
        asked[walk] = (missing if walker is not None else [], before)
    return asked


def _gather(space: AppSpace, walks: Sequence[str], journeys: list[dict[str, Any]],
            asked: Asked, platform: PlatformProfile, why_not: dict[Key, str],
            unreached: set[Key]) -> dict[Key, Material | None]:
    """Each journey's material for each walk. Only looked up with every walk made: one
    second pass keeps every way of seeing at once, and the pass made for a later kind
    (French) may also be the newest picture of an earlier one (dark mode). `unreached`
    gets each walk asked for that did not reach its journey (stopped, or the phone failed)."""
    have: dict[Key, Material | None] = {}
    for walk in walks:
        for j in journeys:
            have[walk, j["id"]] = material(space, walk, j, platform=platform)
        missing, before = asked[walk]
        for j in missing:                        # a walk that was asked for must be the one
            found = have[walk, j["id"]]          # that is judged: never an older one in its place
            if found is not None and found.run == before.get(j["id"]):
                have[walk, j["id"]] = None
                unreached.add((walk, j["id"]))
                why_not.setdefault((walk, j["id"]), "the walk was made again but did not "
                                                    "reach this journey")
    for j in journeys:                           # the light walk, for whoever compares with it
        have.setdefault((LIGHT, j["id"]), material(space, LIGHT, j, platform=platform))
    return have


def _judge_all(space: AppSpace, book: dict[str, Any], journeys: list[dict[str, Any]],
               picked: Sequence[Picked], rules: Rules, tools: Tools,
               have: dict[Key, Material | None], why_not: dict[Key, str],
               unreached: set[Key], could_walk: bool, say: Say, watch: Watch, rejudge: bool,
               should_stop: Callable[[], bool]) -> dict[str, Any]:
    """Hand each picked module its walk of each journey, and file what it says. A result
    that is still current is kept as it is (unless `rejudge`). So is one whose walk was
    made again but did not reach the journey, or whose walk is gone and none was made: a
    real verdict is never replaced with "not checked" for that (it is out of date when its
    walk is, `results.mark_judged_on`)."""
    results = read_results(space)
    if not results and space.results.exists():   # unreadable: kept aside, never written over
        aside = space.results.with_name(space.results.name + ".bad")
        space.results.replace(aside)
        say(f"{space.results.name} could not be read: kept as {aside.name}; starting afresh")
    results.setdefault("journeys", {})
    judged = kept = 0
    for number, j in enumerate(journeys):
        if should_stop():
            say(f"stopped by a person (`journey stop`): {len(journeys) - number} journeys "
                "not judged")
            break
        watch.judging(number, len(journeys), j.get("name", j["id"]), tally(judged, kept))
        entry = results["journeys"].setdefault(j["id"], {})
        entry["name"] = j.get("name", j["id"])
        filed = entry.setdefault("results", {})
        try:
            for p in picked:
                found, plain = have.get((p.walk, j["id"])), have.get((LIGHT, j["id"]))
                light_run = plain.run if plain is not None and p.walk != LIGHT else ""
                old = filed.get(p.key)
                # a real verdict is never replaced with "not checked" for want of a walk:
                # not when the walk made again did not get there, nor when its saved walk
                # is gone and none could be made (no phone)
                gone = found is None and (p.walk, j["id"]) not in unreached
                missed = ((p.walk, j["id"]) in unreached or gone) and _a_verdict(old, p)
                if missed:
                    say(f"{entry['name']}: {p.label}: kept as it was (" + (
                        "its walk is not on disk and none could be made" if gone else
                        "the walk made again did not get to it") + ")")
                if missed or (not rejudge and still_current(old, p, found, light_run)):
                    # judged before versions were recorded: as far as is known, the way
                    # the module judges today; a later bump judges it again
                    old.setdefault("version", p.module.version)
                    old["label"] = p.label
                    kept += 1
                    continue
                result = _judge(p, found, plain, tools, why_not.get((p.walk, j["id"]), ""),
                                could_walk)
                filed[p.key] = {"module": p.module.key, "label": p.label, "walk": p.walk,
                                "run": found.run if found else "", "light_run": light_run,
                                "version": p.module.version, "at": now(),
                                **result.to_dict()}
                judged += 1
                say(f"{entry['name']}: {p.label}: {result.verdict}")
        finally:
            save(space, results, rules, book)    # what is done is kept if a call fails
    save(space, results, rules, book)
    watch.judging(len(journeys), len(journeys), "", tally(judged, kept))
    if judged or kept:
        say(f"modules: {tally(judged, kept)}"
            + (" (nothing they were judged on changed; --rejudge judges them again)"
               if kept else ""))
    return results


def tally(judged: int, kept: int) -> str:
    """How many results a build judged and how many it kept ("3 judged, 5 kept as
    current"; "" before any)."""
    return f"{judged} judged, {kept} kept as current" if judged or kept else ""


def still_current(filed: Any, p: Picked, found: Material | None, light_run: str) -> bool:
    """A result filed earlier is still the answer, so it is not judged again: it is for
    the same module and walk, it was judged on the walk that would be judged now, against
    the same light walk (for a module handed it), by the same version of the module.

    A result that says "not checked" never is: it is always tried again. One filed before
    results recorded a version (or the light walk) counts as current on that point: as far
    as is known, it was judged the way the module judges today."""
    return (isinstance(filed, dict) and found is not None
            and filed.get("verdict") != UNKNOWN
            and filed.get("module") == p.module.key and filed.get("walk") == p.walk
            and filed.get("run") == found.run
            and filed.get("light_run", light_run) == light_run
            and filed.get("version", p.module.version) == p.module.version)


def up_to_date(space: AppSpace, book: dict[str, Any], picked: Sequence[Picked],
               platform: PlatformProfile) -> set[str]:
    """The completed journeys a build of `picked` would ask the model nothing about. A check
    made in code costs nothing, and one that cannot tell on a platform (keyboard focus on
    iOS) says "not checked" each time: neither makes a journey one still to judge."""
    asks = [p for p in picked if p.module.uses_model]
    filed = read_results(space).get("journeys", {})
    done = set()
    for j in book.get("journeys", []):
        results = (filed.get(j["id"]) or {}).get("results") or {}
        if j.get("status") != "completed" or not results:
            continue
        light = material(space, LIGHT, j, lean=True, platform=platform)
        if all(still_current(
                results.get(p.key), p,
                light if p.walk == LIGHT else material(space, p.walk, j, True, platform),
                light.run if light is not None and p.walk != LIGHT else "") for p in asks):
            done.add(j["id"])
    return done


def _a_verdict(filed: Any, p: Picked) -> bool:
    """A result this module filed for this walk, that says something ("not checked" does not)."""
    return (isinstance(filed, dict) and filed.get("verdict") != UNKNOWN
            and filed.get("module") == p.module.key and filed.get("walk") == p.walk)


def _judge(p: Picked, found: Material | None, plain: Material | None, tools: Tools,
           why_not: str, could_walk: bool) -> Result:
    if found is None:
        return not_checked(why_not or (
            f"the {p.walk} walk of this journey could not be made" if could_walk else
            f"this needs a {p.walk} walk of the journey and none is saved: build again "
            "with a phone connected"))
    walked = replace(found.walked, options=p.options,
                     reference=plain.walked if plain and p.walk != LIGHT else None)
    if p.module.judge is None:
        return not_checked(f"{p.module.key} judges single screenshots only")
    return p.module.judge(tools, walked)


def judge_shot(module: Module, tools: Tools, shot: Shot) -> Result:
    """One module on one screenshot from anywhere."""
    if module.judge_shot is None:
        raise ConfigError(f"{module.key} cannot judge a single screenshot; it needs a "
                          "walked journey (`journey build`)")
    return module.judge_shot(tools, shot)


def load_screen(tree: Path) -> Observation:
    """A screen saved by a walk (`shots/0001.json`)."""
    try:
        return screen_from_dict(json.loads(tree.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError) as err:
        raise ConfigError(f"{tree} is not a saved screen: {err}") from err
