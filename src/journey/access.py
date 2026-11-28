"""Accessibility of an app's journeys: the glue between the checks and what walks saved.

The checks are parts of their own. Each takes plain data and returns a result, and none
knows the others or anything here:

    journey.screenreader   could a blind person do it (what is read out, a walk by ear)
    journey.colors         colour and contrast, for people who see colour differently
    journey.layout         does it still fit with the largest text
    journey.keys           can it be done with a keyboard or a switch
    journey.motion         does a screen move by itself or show messages that vanish
    journey.words          are the app's own words plain
    journey.scorecard      all findings laid against the WCAG 2.2 rules

This file feeds them. A walk saves, for every move, the screenshot, the screen's elements
and the control that was used, so most checks run afterwards with no phone (`check_run`).
Some need the phone in a certain state: a walk by ear only, with the largest text, in dark
mode. Those walks are made elsewhere (journey.pipeline.live_walk) on a scratch copy of the
journey list, and their results are recorded here (`record_live`).

Everything said about a journey is kept in one file per app, `access.json`, under the
check's name. Running a check again replaces that check's entry for that journey and
keeps the rest.
"""

import fcntl
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from journey.book import write_json
from journey.colors import review as review_colours
from journey.colors.review import CHECK, FAILS, PASSES
from journey.device import uitree
from journey.errors import ConfigError, LLMError
from journey.explore import read_probe, read_steps, read_tree
from journey.keys import Step as KeyStep
from journey.keys import check as check_keys
from journey.layout import fit
from journey.layout import review as review_layout
from journey.llm import LLM
from journey.motion import from_wait
from journey.scorecard import Evidence, Scorecard, build
from journey.screen import Observation, screen_from_dict
from journey.screenreader import StepView, audit, find, walk
from journey.screenreader.walk import UNKNOWN
from journey.words import review as review_words
from journey.words import texts_of
from journey.workspace import AppSpace, RunSpace

READER, COLOURS, KEYS, WORDS, MOTION = "reader", "colours", "keys", "words", "motion"
BLIND, LARGE_TEXT, DARK, HIGH_CONTRAST = "blind", "large_text", "dark", "high_contrast"
SAVED = (READER, COLOURS, KEYS, WORDS, MOTION)       # run from what a walk saved
LIVE = (BLIND, LARGE_TEXT, DARK, HIGH_CONTRAST)      # need a walk of their own
LABEL = {READER: "screen reader", COLOURS: "colours", KEYS: "keyboard and switch",
         WORDS: "plain words", MOTION: "motion and time", BLIND: "walked by ear",
         LARGE_TEXT: "largest text", DARK: "dark mode", HIGH_CONTRAST: "high-contrast text"}
NO_SCREENS = ("this run did not save its screens (it was made before the check existed): "
              "walk the app again, then run this check")
WORST = {PASSES: 0, CHECK: 1, FAILS: 2}
SETTLE_WAIT = 3.0
DONE = {"completed": "can be done", "unverified": "said done, not confirmed",
        "blocked": "blocked", "partial": "blocked", "not_found": "blocked"}
# A walk that was stopped by a person, ran out of moves or never started says nothing
# about the app: it is "not checked", never a failure.
NO_VERDICT = ("interrupted", "out_of_moves")
MAY_MOVE = "may_move"            # the walk's own wait ran out: a hint, not evidence
Say = Callable[[str], None]


# ---- the results file ---------------------------------------------------------------------
def read_results(space: AppSpace) -> dict[str, Any]:
    """Everything the checks have said about this app's journeys ({} when nothing yet)."""
    if not space.access.exists():
        return {}
    try:
        data: dict[str, Any] = json.loads(space.access.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data


@contextmanager
def _one_at_a_time(space: AppSpace) -> Iterator[None]:
    """Results are read, added to and written back, with model calls in between: two
    checks at once would each drop what the other found. So only one runs per app."""
    space.root.mkdir(parents=True, exist_ok=True)
    with (space.root / ".access.lock").open("w", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ConfigError("another accessibility check is running for this app; wait "
                              "for it to finish") from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _save(space: AppSpace, results: dict[str, Any]) -> None:
    results["at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    results["scorecard"] = scorecard(results).to_dict()
    write_json(space.access, results)


# ---- checks run from what a walk saved ---------------------------------------------------
def check_run(space: AppSpace, run: RunSpace, book: dict[str, Any], llm: LLM,
              journey_id: str = "", only: tuple[str, ...] = (),
              say: Say = lambda line: None) -> dict[str, Any]:
    """Run the saved-screen checks on the journeys `run` walked (or just `journey_id`).
    `only`: the checks to run (default: all of `SAVED`). Returns all results so far."""
    with _one_at_a_time(space):
        return _check_run(space, run, book, llm, journey_id, only, say)


def _check_run(space: AppSpace, run: RunSpace, book: dict[str, Any], llm: LLM,
               journey_id: str, only: tuple[str, ...], say: Say) -> dict[str, Any]:
    steps = read_steps(run)
    names = {j["id"]: j for j in book.get("journeys", [])}
    walked = list(dict.fromkeys(s["journey_id"] for s in steps if s.get("journey_id")))
    if journey_id and journey_id not in walked:
        raise ConfigError(f"this run did not walk {journey_id!r}; it walked: "
                          f"{', '.join(walked) or 'nothing'}")
    results = read_results(space)
    results.setdefault("journeys", {})
    reviewed: dict[str, dict[str, Any]] = {}         # one colour review per kind of screen
    probed = _probes(run, steps)                     # what probes found, by kind of screen
    checks: dict[str, Callable[[dict[str, Any], list[dict[str, Any]]], dict[str, Any]]] = {
        READER: lambda j, s: _reader(run, j, s, llm),
        COLOURS: lambda j, s: _colours(run, s, llm, reviewed),
        KEYS: lambda j, s: _keys(run, s),
        WORDS: lambda j, s: _words(run, s, llm),
        MOTION: lambda j, s: _motion(run, s, probed),
    }
    for jid in ([journey_id] if journey_id else walked):
        journey = names.get(jid, {"name": jid})
        mine = [s for s in steps if s.get("journey_id") == jid]
        entry = results["journeys"].setdefault(jid, {})
        entry["name"] = journey.get("name", jid)
        try:
            for name in (only or SAVED):
                entry[name] = {**checks[name](journey, mine), "run": run.root.name}
                say(f"{entry['name']}: {LABEL[name]}: {entry[name]['verdict']}")
        finally:
            _save(space, results)                    # what is done is kept if a call fails
    _save(space, results)                            # also when no journey had anything to check
    return results


def _probes(run: RunSpace, steps: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """What the walk's probes found, by kind of screen. A probe runs the first time a kind
    of screen is seen, which may be before the journey that later uses it."""
    found: dict[str, dict[str, Any]] = {}
    for s in steps:
        data = read_probe(run, s.get("probe", ""))
        tree = read_tree(run, s.get("tree", "")) if data else None
        if tree is not None:
            found.setdefault(uitree.structure(tree.elements), data)
    return found


def _steps_done(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in steps if s.get("done") and s.get("kind")]


def _reader(run: RunSpace, journey: dict[str, Any], steps: list[dict[str, Any]],
            llm: LLM) -> dict[str, Any]:
    done = _steps_done(steps)
    views = []
    for i, s in enumerate(done):
        screen = read_tree(run, s.get("tree", ""))
        if screen is None:
            continue
        leads_to = done[i + 1].get("screen", "") if i + 1 < len(done) else (
            journey.get("done_when") or journey.get("goal") or "the end of this")
        views.append(StepView(screen=screen, kind=s["kind"], target=int(s.get("target", -1)),
                              name=s.get("screen", ""), leads_to=leads_to))
    if not views:
        return {"verdict": UNKNOWN, "summary": NO_SCREENS, "steps": []}
    return walk(llm, journey.get("name", ""), journey.get("goal", ""), views).to_dict()


def _distinct_screens(run: RunSpace, steps: list[dict[str, Any]]
                      ) -> list[tuple[str, dict[str, Any], Observation | None]]:
    """Each distinct screen of a journey once: (a key for it, its step, its elements)."""
    out, seen = [], set()
    for s in steps:
        shot = s.get("shot", "")
        if not shot or not (run.root / shot).exists():
            continue
        tree = read_tree(run, s.get("tree", ""))
        key = uitree.structure(tree.elements) if tree else s.get("signature") or shot
        if key not in seen:
            seen.add(key)
            out.append((key, s, tree))
    return out


def _colours(run: RunSpace, steps: list[dict[str, Any]], llm: LLM,
             reviewed: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Each kind of screen is reviewed once per command. A journey that shows a kind of
    screen another journey already had reviewed gets that review, with the screenshot it
    was made from, so a finding always sits next to the picture it is about."""
    screens, skipped = [], 0
    for key, s, tree in _distinct_screens(run, steps):
        if key not in reviewed:
            try:
                result = review_colours(llm, (run.root / s["shot"]).read_bytes(),
                                        tree.elements if tree else ())
            except LLMError as err:
                if type(err) is not LLMError:
                    raise                            # a plan limit stops the whole check
                skipped += 1                         # one screen failed: go on with the rest
                continue
            reviewed[key] = {"shot": s["shot"], "screen": s.get("screen", ""),
                             **result.to_dict()}
        screens.append(reviewed[key])
    return _worst_of(screens, skipped)


def _worst_of(screens: list[dict[str, Any]], skipped: int = 0) -> dict[str, Any]:
    missed = f"; {skipped} could not be reviewed" if skipped else ""
    if not screens:
        return {"verdict": UNKNOWN, "summary": "no screenshots to review" + missed,
                "screens": []}
    worst = max((r["verdict"] for r in screens), key=lambda v: WORST[v])
    failing = sum(1 for r in screens if r["verdict"] == FAILS)
    summary = (f"{failing} of {len(screens)} screens fail" if failing
               else f"{len(screens)} screens reviewed, none fail")
    return {"verdict": worst, "summary": summary + missed, "screens": screens}


def _keys(run: RunSpace, steps: list[dict[str, Any]]) -> dict[str, Any]:
    views = []
    for s in _steps_done(steps):
        screen = read_tree(run, s.get("tree", ""))
        if screen is None:
            continue
        action = str(s.get("action", ""))
        views.append(KeyStep(screen=screen, kind=s["kind"], target=int(s.get("target", -1)),
                             name=s.get("screen", ""),
                             direction=action.rsplit(" ", 1)[-1] if s["kind"] == "scroll"
                             else ""))
    if not views:
        return {"verdict": UNKNOWN, "summary": NO_SCREENS, "steps": []}
    return check_keys(views).to_dict()


def _words(run: RunSpace, steps: list[dict[str, Any]], llm: LLM) -> dict[str, Any]:
    screens = [(s.get("screen", ""), texts_of(tree.elements))
               for _, s, tree in _distinct_screens(run, steps) if tree is not None]
    if not screens:
        return {"verdict": UNKNOWN, "summary": NO_SCREENS, "seen": []}
    return review_words(llm, screens).to_dict()


def _motion(run: RunSpace, steps: list[dict[str, Any]],
            probed: dict[str, dict[str, Any]]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    watched = 0
    for key, s, tree in _distinct_screens(run, steps):
        found = probed.get(key, {}).get("motion") if tree is not None else None
        if found is not None:
            watched += 1
            findings += [{**f, "screen": s.get("screen", "")} for f in found.get("findings", [])]
    hints: list[dict[str, Any]] = []
    if not watched:                              # no screen was watched: the walk's own waits
        seen: set[str] = set()
        for s in steps:
            if "settled" in s and not s["settled"] and s.get("screen", "") not in seen:
                seen.add(s.get("screen", ""))
                hints += [{**f.to_dict(), "kind": MAY_MOVE, "screen": s.get("screen", "")}
                          for f in from_wait(False, SETTLE_WAIT)]
    if not any("settled" in s for s in steps):
        return {"verdict": UNKNOWN, "summary": NO_SCREENS, "findings": []}
    if watched:
        return {"verdict": FAILS if findings else PASSES, "findings": findings,
                "summary": (f"{len(findings)} findings; " if findings
                            else "nothing moved by itself; ")
                + f"{watched} screens were watched for movement"}
    # Without a watch there is only "it was still changing when the wait ran out", which a
    # slow page does too. That is a reason to look, not a finding against a rule.
    return {"verdict": CHECK if hints else PASSES, "findings": hints,
            "summary": (f"{len(hints)} screens were still changing after {SETTLE_WAIT:.0f} "
                        "seconds; run the motion walk to time them" if hints
                        else "nothing was still changing when the walk looked; the motion "
                             "walk times each screen")}


# ---- results of walks made under a condition ---------------------------------------------
def record_live(space: AppSpace, key: str, run: RunSpace, walked: dict[str, Any], llm: LLM,
                say: Say = lambda line: None) -> dict[str, Any]:
    """Record a walk that was made by ear, with the largest text, in dark mode or with
    high-contrast text. `walked`: the scratch journey list that walk left behind. The
    screens it saved are reviewed here: layout for large text, colours for the other two."""
    if key not in LIVE:
        raise ConfigError(f"unknown live check {key!r}; known: {', '.join(LIVE)}")
    with _one_at_a_time(space):
        return _record_live(space, key, run, walked, llm, say)


def _record_live(space: AppSpace, key: str, run: RunSpace, walked: dict[str, Any], llm: LLM,
                 say: Say) -> dict[str, Any]:
    steps = read_steps(run)
    results = read_results(space)
    results.setdefault("journeys", {})
    reviewed: dict[str, dict[str, Any]] = {}
    for j in walked.get("journeys", []):
        mine = [s for s in steps if s.get("journey_id") == j["id"]]
        if not mine:
            continue
        status = j.get("status", "")
        entry = results["journeys"].setdefault(j["id"], {})
        entry.setdefault("name", j.get("name", j["id"]))
        found: dict[str, Any] = {
            "walk": DONE.get(status, "not walked"), "moves": len(mine), "run": run.root.name,
            "outcome": j.get("check") or j.get("outcome", ""),
            "stopped_by": j.get("stopped_by", "")}
        if status not in DONE or j.get("stopped_by") in NO_VERDICT:
            entry[key] = {**found, "walk": "not finished", "verdict": UNKNOWN,
                          "summary": ("the walk did not get to an end ("
                                      + (found["outcome"] or j.get("stopped_by") or "not walked")
                                      + "): walk it again")[:300]}
            say(f"{entry['name']}: {LABEL[key]}: {UNKNOWN}")
            continue
        try:
            if key == BLIND:
                found["verdict"] = found["walk"]
                found["summary"] = (found["outcome"] or found["walk"])[:300]
            else:
                found.update(_layout(run, mine, llm) if key == LARGE_TEXT
                             else _colours(run, mine, llm, reviewed))
                if status not in ("completed", "unverified"):
                    found["verdict"] = FAILS         # the app stopped the walk under this setting
                    found["summary"] = (f"the walk was {found['walk']} under this setting: "
                                        f"{found['outcome']}")[:300]
            entry[key] = found
            say(f"{entry['name']}: {LABEL[key]}: {found['verdict']}")
        finally:
            _save(space, results)
    _save(space, results)
    return results


def _layout(run: RunSpace, steps: list[dict[str, Any]], llm: LLM) -> dict[str, Any]:
    screens, skipped = [], 0
    for _, s, tree in _distinct_screens(run, steps):
        try:
            result = review_layout(llm, (run.root / s["shot"]).read_bytes(), tree)
        except LLMError as err:
            if type(err) is not LLMError:
                raise
            skipped += 1
            continue
        screens.append({"shot": s["shot"], "screen": s.get("screen", ""), **result.to_dict()})
    return _worst_of(screens, skipped)


# ---- the scorecard ------------------------------------------------------------------------
def scorecard(results: dict[str, Any]) -> Scorecard:
    """Everything in `results`, laid against the WCAG 2.2 rules."""
    evidence: list[Evidence] = []
    ran: set[str] = set()
    for entry in results.get("journeys", {}).values():
        name = entry.get("name", "")
        for check in (*SAVED, *LIVE):
            found = entry.get(check)
            if not found or found.get("verdict") == UNKNOWN:
                continue
            ran.add(check)
            evidence += _evidence(check, name, found)
    return build(evidence, ran)


def _evidence(check: str, journey: str, found: dict[str, Any]) -> list[Evidence]:
    def one(kind: str, where: str, detail: str) -> Evidence:
        return Evidence(kind=kind, check=check, journey=journey, where=where, detail=detail)

    out: list[Evidence] = []
    if check == READER:
        seen = set()
        for s in found.get("steps", []):
            if s["outcome"] in ("unlabeled", "lost", "misled"):
                out.append(one(s["outcome"], s.get("screen", ""), s.get("why", "")))
            for f in s.get("findings", []):
                key = (s.get("screen", ""), f["kind"], f["index"])
                if key not in seen:
                    seen.add(key)
                    out.append(one(f["kind"], s.get("screen", ""), f["detail"]))
    elif check in (COLOURS, DARK, HIGH_CONTRAST, LARGE_TEXT):
        for screen in found.get("screens", []):
            where = screen.get("screen", "")
            out += [one("contrast", where, f"\"{m['text']}\": {m['ratio']} to 1, needs "
                                           f"{m['needed']}")
                    for m in screen.get("contrast_failures", [])]
            out += [one(p["kind"], where, p["detail"]) for p in screen.get("problems", [])]
            out += [one(s["kind"], where, f"{s.get('where', '')}: {s['what']}".strip(": "))
                    for s in screen.get("seen", [])]
        if check == LARGE_TEXT and found.get("walk") not in ("can be done",
                                                             "said done, not confirmed"):
            out.append(one("large_text_stuck", "", found.get("summary", "")))
    elif check == KEYS:
        out += [one(s["outcome"], s.get("screen", ""), s.get("why", ""))
                for s in found.get("steps", []) if s["outcome"] in ("unreachable", "gesture")]
    elif check == WORDS:
        out += [one(s["kind"], s.get("screen", ""), f"\"{s['words']}\": {s['why']}")
                for s in found.get("seen", [])]
    elif check == MOTION:
        out += [one(f["kind"], f.get("screen", ""), f["detail"])
                for f in found.get("findings", [])]
    elif check == BLIND and found.get("verdict") == "blocked":
        out.append(one("blind_stuck", "", found.get("summary", "")))
    return out


# ---- one screenshot -------------------------------------------------------------------------
def check_screen(llm: LLM, png: bytes, screen: Observation | None = None,
                 want: str = "", large_text: bool = False) -> dict[str, Any]:
    """The checks that work on one screenshot. `screen`: its elements, when they were
    saved (the screen reader, keyboard and words checks need them); `want`: something to
    find on it by ear; `large_text`: the picture was taken with the largest text."""
    out: dict[str, Any] = {
        COLOURS: review_colours(llm, png, screen.elements if screen else ()).to_dict()}
    if large_text:
        out[LARGE_TEXT] = review_layout(llm, png, screen).to_dict()
    if screen is None:
        out[READER] = {"note": "no screen elements were given (--tree), so the screen-reader "
                               "and words checks were not run: a picture alone does not say "
                               "what a screen reader would read"}
        return out
    out[READER] = audit(screen).to_dict()
    if want:
        pick = find(llm, screen, want)
        out[READER]["find"] = {"want": want, "picked": pick.heard, "sure": pick.sure,
                               "trouble": pick.trouble}
    out["fit"] = [p.to_dict() for p in fit(screen)]
    out[WORDS] = review_words(llm, [("this screen", texts_of(screen.elements))]).to_dict()
    return out


def load_screen(tree: Path) -> Observation:
    """A screen saved by a walk (`shots/0001.json`)."""
    try:
        return screen_from_dict(json.loads(tree.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError) as err:
        raise ConfigError(f"{tree} is not a saved screen: {err}") from err
