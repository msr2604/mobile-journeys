"""The three stages, wired. This is the composition root: the one place that builds real
adapters (the Claude Code model, the adb device) and hands them to the stage logic, which
only knows the interfaces. It is also where the app's platform profile is picked
(`Context.profile`) and handed to the guard, the replayer and the modules.

    research(app)  ->  book.json            journeys from public information
    analyze(app)   ->  source.json          screens and paths in the code
    explore(app)   ->  runs/<id>/           the walk: screenshots, steps, coverage, report
    build(app)     ->  results.json         the picked modules, on the walked journeys
    lessons(app)   ->  lessons.json         what the run suggests changing in journey itself
"""

import json
import logging
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from a11y_lens import modules
from a11y_lens.module import LIGHT, Tools, Walked
from a11y_lens.screenreader.view import ByEar
from journey_core.book import Book, BookStore, check_ids, read_book, read_events, write_json
from journey_core.errors import (
    ConfigError,
    DeviceError,
    JourneyError,
    LLMError,
    NotRestoredError,
    PlanLimitError,
)
from journey_core.llm import LLM, Request, ask_with_retry
from journey_core.llm import make_llm as backend_llm
from journey_core.platform import ANDROID, PlatformProfile, profile_for
from journey_core.stopping import QuietWindow
from journey_core.workspace import CAPTURE_WALK, AppSpace, Workspace
from journey_finder import Researcher, ResearchResult
from journey_finder import prompts as research_prompts
from journey_finder.sources import SourceChecker
from journey_walker.device.android import AndroidDevice
from journey_walker.device.android.settings import applied, for_android, not_english
from journey_walker.device.conditions import (
    DARK,
    LANGUAGE_TAG,
    LARGE_TEXT,
    LIGHT_MODE,
    Condition,
    language,
)
from journey_walker.device.ios import IOSDevice
from journey_walker.explore import (
    Explorer,
    ExploreResult,
    Probe,
    Recorded,
    Recorder,
    Replayer,
    RunRecord,
    Script,
    Verifier,
    read_steps,
)
from journey_walker.explore import prompts as explore_prompts
from journey_walker.explore.agent import CLEAR, NO_SNAPSHOT, SNAPSHOT
from journey_walker.safety import Guard

from journey import builder, builds, score, telemetry, wcag21
from journey.activity import (
    DONE,
    FAILED,
    PAUSED,
    Activity,
    how_ended,
    how_run_ended,
    running,
)
from journey.catalog import App, Platform, all_apps
from journey.config import Settings
from journey.coverage import Affected, Coverage, measure, screens_by_journey, seen_from_steps
from journey.coverage import affected as affected_by
from journey.lessons import LessonBook, Reflection, collect, reflect
from journey.live import app_state, walk_runs
from journey.report import write_report
from journey.source import (
    SourceMap,
    analyze,
    changed_files,
    commit_of,
    ensure_checkout,
    local_folder,
)

log = logging.getLogger(__name__)


def make_llm(s: Settings, effort: str = "") -> LLM:
    """The model behind the configured backend, at `effort` (or the default one), made
    the way every tool of the family makes it (journey_core.llm.make_llm): the API
    backend says at once when its library or its key is missing."""
    return backend_llm(s.backend, s.model, effort or s.effort,
                       image_max_side=s.model_image_side)


# How a stage ends when a person asked it to stop (`journey stop`).
STOPPED_BY_PERSON = "stopped by a person"


@dataclass(frozen=True, slots=True)
class Context:
    settings: Settings
    workspace: Workspace
    app: App
    platform: Platform
    # when the command began: a stop asked since then is this command's, and is not
    # thrown away by a stage that starts later (a walk after a long source count)
    began: float = field(default_factory=time.time)

    @property
    def space(self) -> AppSpace:
        return self.workspace.app(self.app, self.platform)

    @property
    def profile(self) -> PlatformProfile:
        """What the app's platform calls ids, dialogs and the system's own packages: the
        one place it is picked, for everything below that reads a screen."""
        return profile_for(self.platform.value)

    def llm(self, effort: str = "") -> LLM:
        return make_llm(self.settings, effort)

    def snapshot(self, named: str = "") -> str:
        """The emulator snapshot a walk starts from: the one named on the command line,
        else this app's own, else the one in the settings ("" when none is set)."""
        return named or self.app.snapshot or self.settings.snapshot

    def reset(self, named: str = "") -> str:
        """How the app is put back between journeys: the way named on the command line,
        else the setting ("clear" or "snapshot", journey.config.RESETS)."""
        return named or self.settings.reset

    def snapshot_warning(self, named: str = "") -> str:
        """One line for a command about to walk without a snapshot ("" with one): the app
        then starts each journey from cleared data, and whatever set-up a snapshot would
        have held is done again (or lost, where onboarding does not do it). A simulator has
        no snapshots, so on iOS there is nothing to warn about."""
        if self.platform is Platform.IOS or self.snapshot(named):
            return ""
        return f"warning: {NO_SNAPSHOT} (save one with `journey snapshot save NAME`)"

    def stop_requested(self) -> bool:
        return (self.space.root / "stop").exists()

    def stop_asked_since(self, when: float) -> bool:
        """A stop was asked at `when` (a timestamp) or later."""
        try:
            return (self.space.root / "stop").stat().st_mtime >= when
        except OSError:
            return False

    def clear_stop(self) -> None:
        (self.space.root / "stop").unlink(missing_ok=True)


def research(ctx: Context, llm: LLM | None = None,
             checker: SourceChecker | None = None) -> ResearchResult:
    """Stage 1. `checker` opens every cited page and looks for the quote; the default one
    reads the public web."""
    checker = checker or SourceChecker(cache_dir=ctx.space.research / "pages")
    with BookStore(ctx.space) as store:
        book = store.open(ctx.app.id, ctx.platform.value)
        ctx.clear_stop()
        researcher = Researcher(llm or ctx.llm(), book, ctx.space,
                                QuietWindow(ctx.settings.quiet_seconds),
                                parallel=ctx.settings.research_parallel,
                                should_stop=ctx.stop_requested, checker=checker)
        with running(ctx.space, "research", "Research", [RESEARCH]) as activity:
            activity.step(RESEARCH[0])
            done = researcher.run(ctx.app, ctx.platform)
            activity.note(done.stopped)
            return done


def analyze_source(ctx: Context, source_dir: Path | None = None, version: str = "") -> SourceMap:
    """Count screens and paths for `ctx.platform`. `source_dir`: an existing checkout to
    read; otherwise the repository is cloned into the workspace (at the tag matching
    `version`, when given)."""
    repo = ctx.app.repo(ctx.platform)
    if source_dir is None and not repo:
        raise ConfigError(f"no source for {ctx.app.id} on {ctx.platform.label}: set "
                          f"{ctx.platform.value}_repo in apps.toml, or pass --source FOLDER")
    root = ensure_checkout(repo, ctx.workspace.checkout(repo), version, source_dir)
    source = analyze(ctx.app, ctx.platform, root, commit_of(root))
    write_json(ctx.space.source, source.to_dict())
    return source


def explore(ctx: Context, serial: str = "", snapshot: str = "", rewalk: bool = False,
            llm: LLM | None = None, device: AndroidDevice | None = None,
            capture: Sequence[str] = (), reset: str = "",
            journey_ids: Sequence[str] = ()) -> ExploreResult:
    """Stage 3: the agent walks the journeys. `capture`: the other ways each new screen of
    a journey is also kept ("dark", "large-text", "motion", "language=fr"), so that the
    modules need no second pass afterwards. `reset`: how the app is put back between
    journeys ("clear" or "snapshot"; default: the setting). `journey_ids`: walk these
    alone, again even when they were walked, and look for nothing more."""
    _can_capture(ctx.platform, capture)
    with running(ctx.space, "explore", "Walk of the app", [EXPLORE, WRAP]) as activity:
        with BookStore(ctx.space) as store:
            book = store.open(ctx.app.id, ctx.platform.value)
            only = _walkable(book, journey_ids)
            if not book.journeys:        # nothing public was found, or nobody looked
                log.info("%s", NO_LIST.format(app=ctx.app.id))
            if ctx.stop_asked_since(ctx.began):      # asked during this command's earlier
                activity.note(STOPPED_BY_PERSON)     # stages: nothing is walked
                return ExploreResult(0, STOPPED_BY_PERSON)
            ctx.clear_stop()                 # left over from before: ours to clear
            activity.step(EXPLORE[0], total=len(only))   # 0: the whole list
            package = ctx.app.package(ctx.platform)
            phone = _phone(serial, device, ctx.platform, package)
            try:
                # simulators have no snapshots: every iOS journey starts from cleared data
                snapshot = ctx.snapshot(snapshot) if ctx.platform is Platform.ANDROID else ""
                if snapshot:
                    log.info("loading emulator snapshot %s", snapshot)
                    phone.load_snapshot(snapshot)
                _ensure_installed(ctx, phone, package,
                                  snapshot if ctx.reset(reset) == SNAPSHOT else "")
                _in_english(phone, package)
                if rewalk and not only:      # only now: nothing is thrown away for a phone
                    book.reset_walks("journey", everything=True)    # that cannot walk
                # a journey named alone is put back only as its own walk starts: until then
                # it keeps its walk and its verdict (journey_walker.explore.agent)
                run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                record = RunRecord(run_id=run_id, app=ctx.app.id, platform=ctx.platform.value,
                                   model=ctx.settings.model, effort=ctx.settings.explore_effort,
                                   prompt_version=explore_prompts.VERSION, device=phone.serial,
                                   app_version=phone.app_version(package), snapshot=snapshot,
                                   extra={"screen_reader": phone.reader.name,
                                          "model_image_side": ctx.settings.model_image_side,
                                          builder.CAPTURED: list(capture),
                                          # not a run of the whole list (journey.live)
                                          **({"only": sorted(only)} if only else {})})
                signed_out = _warn_if_signed_in(phone, record)
                _say_deletes_are_refused(snapshot, signed_out, record)
                variants, probes = _capturing(capture, phone, package)
                guard = guard_for(ctx, package, snapshot, signed_out)
                fresh_phone, kind = _resetting(phone, snapshot, package, ctx.reset(reset),
                                               guard, record)
                explorer = Explorer(
                    llm=llm or ctx.llm(ctx.settings.explore_effort), device=phone,
                    # the second look at "completed" is one judgement call per journey: full effort
                    verifier=Verifier(llm or ctx.llm()), guard=guard,
                    book=book, recorder=Recorder(ctx.space.run(run_id)),
                    quiet=QuietWindow(ctx.settings.quiet_seconds),
                    app=ctx.app, platform=ctx.platform, record=record,
                    max_moves_per_journey=ctx.settings.max_moves_per_journey,
                    max_free_moves=ctx.settings.max_free_moves, should_stop=ctx.stop_requested,
                    settle_seconds=ctx.settings.settle_seconds, theme=LIGHT,
                    variants=variants, probes=probes, only=only,
                    # every journey starts afresh, in light mode
                    fresh_phone=fresh_phone, reset_kind=kind, starts_clean=bool(snapshot))
                with applied(phone, LIGHT_MODE):     # the walk of the list is a light walk
                    result = explorer.run()
                activity.note(result.stopped)
            finally:
                phone.close()                # stops the screen helper, gives the emulator back
        activity.step(WRAP[0])           # the app's lock is free; the record goes on
        finish_run(ctx, run_id)
        try:                             # best effort: a run is complete without its lessons
            lessons(ctx, run_id, llm)    # the caller's model, if one was given
        except JourneyError as err:
            log.warning("no lessons from this run: %s", err)
    return result


# What a walk of an empty list says as it begins.
NO_LIST = ("no journeys on the list of {app} yet: the walk looks around the app for them, and "
           "walks what it finds. `journey research {app}` looks for more in public pages")


def _walkable(book: Book, journey_ids: Sequence[str]) -> frozenset[str]:
    """The named journeys, checked before the phone is touched: each is listed, and can
    be walked (not removed, not one that needs an account)."""
    check_ids((j.id for j in [*book.journeys, *book.removed]), journey_ids, book.app_id,
              hint=f"`journey status {book.app_id}` shows each journey's id")
    for journey_id in journey_ids:
        journey = book.get(journey_id)
        if journey is not None and (journey.needs_account or not journey.status.live):
            why = "needs a signed-in account" if journey.needs_account else "was removed"
            raise ConfigError(f"{journey_id} is not walked: it {why}")
    return frozenset(journey_ids)


def check_phone(ctx: Context, serial: str = "", snapshot: str = "",
                device: AndroidDevice | None = None) -> None:
    """Raise ConfigError now if a walk could not start: no emulator, the app (or the
    snapshot the walk starts from) is not on it, or the phone or the app is not in
    English (without a snapshot; a snapshot's language is checked when the walk loads
    it). Asked before anything that costs."""
    ios = ctx.platform is Platform.IOS
    phone: AndroidDevice = device or (
        IOSDevice(ctx.app.package(ctx.platform), serial=serial)  # type: ignore[assignment]
        if ios else AndroidDevice(serial=serial))
    try:
        named = "" if ios else ctx.snapshot(snapshot)
        if named:                        # the app is whatever the snapshot holds
            if named not in phone.snapshots():
                raise ConfigError(f"{phone.serial} has no snapshot named {named!r}; save "
                                  f"it with `journey snapshot save {named}`")
        else:
            # a snapshot's language is known once it is loaded, by the walk
            _ensure_installed(ctx, phone, ctx.app.package(ctx.platform))
            _in_english(phone, ctx.app.package(ctx.platform))
    finally:
        phone.close()


def _ensure_installed(ctx: Context, phone: AndroidDevice, package: str,
                      from_snapshot: str = "") -> None:
    """The app is on the phone, in the newest build `journey add` kept when one is kept;
    else a ConfigError that says how to get it. `from_snapshot`: see `install_kept`."""
    present = phone.installed(package)
    builds.install_kept(ctx.workspace, ctx.platform, package, phone.serial, present=present,
                        from_snapshot=from_snapshot)
    if present or phone.installed(package):
        return
    raise ConfigError(f"{package} is not installed on {phone.serial}; install it, or keep "
                      f"a build with `journey add FILE` or `journey add {package} --from "
                      f"STORE`")


def _in_english(phone: AndroidDevice, package: str) -> None:
    """Raise ConfigError when the phone or the app is not set to English: the guard reads
    English words, so no walk is made in another language. Asked where every walk starts,
    after its snapshot is loaded and before anything is pressed or thrown away. A walk
    that shows screens in another language (the second pass) sets that for a moment
    later, and puts it back."""
    problem = not_english(phone, package)
    if problem:
        raise ConfigError(problem)


# What a walk says, once, when the phone has an account on it. It still walks: an
# emulator is often signed in to Google so that apps can be installed from the store.
SIGNED_IN = ("{serial} has {count} on it ({kinds}). Walks are meant for a signed-out "
             "phone: an app that signs itself in with the phone's account is walked "
             "signed in, and what the agent saves or follows there is real. The guard "
             "still refuses to pay, publish or send, and on this phone to delete or "
             "clear. To be safe, remove the account (Settings > Passwords & accounts) "
             "before you save the snapshot")

# What a walk from a snapshot says, once, when the phone has an account or its accounts
# could not be read: deleting and clearing are refused, as in a walk with no snapshot.
# The guard's own words for each refusal ("start from a snapshot to allow it") do not
# say this, so the walk does, and keeps it with the run (`deletes` in run.json).
NOT_RESTORABLE = ("the phone may be signed in, so deleting and clearing are refused, "
                  "though this walk starts from a snapshot: a snapshot puts the phone "
                  "back, but not what an app synced to a server. To allow them, save the "
                  "snapshot with no account on the phone")


def _warn_if_signed_in(phone: AndroidDevice, record: RunRecord) -> bool:
    """Warn, once per walk, when the phone lists an account, and keep it with the run
    (`accounts` in run.json): how many and of which kinds, never their names. The walk
    is not refused. Nothing checks that the app itself is signed out: that is told to
    the agent, and the guard refuses the buttons that sign in. True only when the phone
    was read and lists no account."""
    try:
        kinds = phone.accounts()
    except DeviceError as err:
        log.warning("could not ask %s for its accounts (%s): check that it is signed out",
                    phone.serial, str(err)[:80])
        record.extra["accounts"] = {"read": False}
        return False
    if not kinds:
        return True
    count = "an account" if len(kinds) == 1 else f"{len(kinds)} accounts"
    warning = SIGNED_IN.format(serial=phone.serial, count=count,
                               kinds=", ".join(sorted(set(kinds))))
    record.extra["accounts"] = {"read": True, "count": len(kinds),
                                "kinds": sorted(set(kinds)), "warning": warning}
    log.warning("%s", warning)
    return False


def _say_deletes_are_refused(snapshot: str, signed_out: bool, record: RunRecord) -> None:
    """A walk from a snapshot that may still not delete or clear (`guard_for`) says why,
    once, and keeps it with the run (`deletes` in run.json), as mobile-journey-walker's
    own set-up does."""
    if snapshot and not signed_out:
        record.extra["deletes"] = NOT_RESTORABLE
        log.warning("%s", NOT_RESTORABLE)


# The steps a command's record names (journey.activity): (key, what a person reads).
RESEARCH = ("research", "Research")
SOURCE = ("source", "Count the source")
EXPLORE = ("explore", "Walk the app")
WRAP = ("wrap", "Report and lessons")
JUDGE = ("judge", "Modules")


def walk_step(kind: str) -> tuple[str, str]:
    """The step of a walk made for modules: ("walk:large-text", "Large text walk")."""
    if kind == CAPTURE:
        return f"walk:{kind}", "Second pass (pictures)"
    name = kind.replace(LANGUAGE, "language ").replace("-", " ")
    return f"walk:{kind}", f"{name[:1].upper()}{name[1:]} walk"


class _BuildWatch:
    """Writes a build's plan and its judging into the command's record."""

    def __init__(self, activity: Activity) -> None:
        self._activity = activity

    def plan(self, walks: Sequence[str], journeys: int) -> None:
        # everything that is captured is made in one second pass: one step for all of it
        made = dict.fromkeys(CAPTURE if captured_in_walk(w) else w for w in walks)
        self._activity.plan([*(walk_step(w) for w in made), JUDGE])

    def judging(self, done: int, total: int, journey: str, tally: str = "") -> None:
        self._activity.step(JUDGE[0])
        self._activity.progress(done, total, " · ".join(filter(None, (journey, tally))))


def _phone(serial: str, device: AndroidDevice | None, platform: Platform = Platform.ANDROID,
           package: str = "") -> AndroidDevice:
    """The phone a walk drives. One we open ourselves is claimed for the walk, so no other
    journey process (for any app, in any workspace) drives the same emulator or simulator;
    a phone handed in is its owner's business. On iOS, a simulator (IOSDevice keeps the
    same methods a walk uses)."""
    if device is not None:
        return device
    phone: AndroidDevice = (IOSDevice(package, serial=serial)  # type: ignore[assignment]
                            if platform is Platform.IOS else AndroidDevice(serial=serial))
    try:
        phone.claim()
    except JourneyError:
        phone.close()
        raise
    return phone


# The phone settings a walk can be made under, by the walk's name. A walk named
# "language=fr" sets the app's language. A walk no setting is named for ("by-ear",
# "motion") is one a module brings its own equipment to: a way of perceiving, or a probe.
# Every walk also names its theme: dark for the dark walk, light for every other one. The
# phone is set to it for the walk, and the app is seen to show it (journey_walker.explore.agent).
SETTINGS: dict[str, Condition] = {"large-text": LARGE_TEXT, "dark": DARK}
DARK_WALK = "dark"
CAPTURE = CAPTURE_WALK       # the second pass: the saved route again, keeping each screen
                             # every other way a module asked for
# What each walk is, in a sentence, for whoever reads its name (the dashboard, the docs).
WALKS_ABOUT: dict[str, str] = {
    LIGHT: "The walk: the agent goes through each journey by sight, with the phone and "
           "the app in light mode.",
    CAPTURE: "The second pass: the saved route is followed again, and each new screen is "
             "also kept in dark mode, with larger text, and so on. Nothing is pressed "
             "while the phone is switched.",
    DARK_WALK: "Each screen of the route, as dark mode shows it.",
    "large-text": "Each screen of the route, with the phone's text at its largest (200%).",
    "motion": "Each new screen of the route, first watched for a few seconds without "
              "a touch, to see what moves or vanishes by itself.",
    "by-ear": "Walked with no picture: the agent gets only what a screen reader says and "
              "finds its own way.",
    "language": "Each screen of the route, with the app set to another language. "
                "Nothing is pressed in that language.",
}
LANGUAGE = "language="


def captured_in_walk(walk: str) -> bool:
    """Is this way of seeing a journey captured during the light walk (a phone setting, a
    language, or a module's probe), and not a walk of its own (by ear)?"""
    if walk in SETTINGS or walk.startswith(LANGUAGE):
        return True
    return any(m.walk == walk and m.probe is not None and m.view is None for m in modules.ALL)


def capture_names(text: str) -> tuple[str, ...]:
    """The ways of seeing named in a list like "dark,large-text,language=fr" ("" or
    "none": none). Each must be one a walk can capture."""
    names = tuple(dict.fromkeys(n.strip() for n in text.split(",") if n.strip()))
    if names in ((), ("none",)):
        return ()
    known = [*SETTINGS, f"{LANGUAGE}CODE",
             *(m.walk for m in modules.ALL if m.probe is not None and m.view is None)]
    for name in names:
        if not captured_in_walk(name) or name == LANGUAGE:
            raise ConfigError(f"cannot capture {name!r} during a walk; known: "
                              f"{', '.join(known)}, or none")
        tag = name.removeprefix(LANGUAGE) if name.startswith(LANGUAGE) else ""
        if tag and not LANGUAGE_TAG.fullmatch(tag):      # said here, before anything is
            raise ConfigError(f"{tag!r} is not a language tag; use one like fr, ar or "
                              "pt-BR")                   # spent or reset for the walk
    return names


def _can_capture(platform: Platform, names: Sequence[str]) -> None:
    """Raise ConfigError when this platform cannot capture one of `names`. An iOS app
    takes another language only when it starts again, and a screen is photographed in
    place: languages are captured on Android alone."""
    if platform is Platform.IOS and any(n.startswith(LANGUAGE) for n in names):
        raise ConfigError("an iOS app changes language only when it restarts, so screens "
                          "are not captured in another language on iOS; capture dark, "
                          "large-text or motion")


class _Shown:
    """One way to show a screen for a moment (journey_walker.explore.view.Variant): a phone
    setting that is put back as soon as the picture is taken."""

    def __init__(self, name: str, phone: AndroidDevice, condition: Condition) -> None:
        self.name = name
        self._phone = phone
        self._condition = condition

    def shown(self) -> AbstractContextManager[None]:
        return applied(self._phone, self._condition)


def _capturing(names: Sequence[str], phone: AndroidDevice, package: str
               ) -> tuple[tuple[_Shown, ...], tuple[Probe, ...]]:
    """What a walk is given to capture `names`: a variant for each phone setting or
    language, and the probe of each module that watches a screen."""
    variants, probes = [], []
    for name in names:
        if name.startswith(LANGUAGE):
            variants.append(_Shown(name, phone, language(name.removeprefix(LANGUAGE), package)))
        elif name in SETTINGS:
            variants.append(_Shown(name, phone, SETTINGS[name]))
        else:
            probes += [m.probe for m in modules.ALL if m.walk == name and m.probe is not None]
    return tuple(variants), tuple(probes)


STOPPED = "stopped by a person (`journey stop`) before this walk began"
# in what `build` returns, not in the file: how a walk for the modules gave up, when one did
GAVE_UP = "walk_gave_up"


def judged_on(space: AppSpace, results: dict[str, Any]) -> int:
    """For the views: only the results that count are shown, each says which walk it was
    judged on and whether that is out of date, and the scorecard is of them as the list
    stands now (`builder.mark_judged_on`). Returns how many are out of date."""
    return builder.mark_judged_on(space, results, rules=modules.rules())


def guard_for(ctx: Context, package: str, snapshot: str = "",
              signed_out: bool = False) -> Guard:
    """The guard for a walk of this app. Deleting and clearing are allowed only from a
    snapshot on a phone known to have no account (`signed_out`): a snapshot puts the phone
    back, not a server, and an app signed in with the phone's account may sync a delete.
    In an app with no account "Save changes" stays on the phone, so it may be pressed."""
    return Guard(package, restorable=bool(snapshot) and signed_out, platform=ctx.profile,
                 local_saves=ctx.app.account == "none")


def build(ctx: Context, picked: Sequence[modules.Pick], journey_ids: Sequence[str] = (),
          serial: str = "", rewalk: bool = False, walk: bool = True, llm: LLM | None = None,
          device: AndroidDevice | None = None, snapshot: str = "",
          say: Callable[[str], None] = lambda line: None,
          warn: Callable[[str], None] = lambda line: None, reset: str = "",
          rejudge: bool = False) -> dict[str, Any]:
    """Run the picked modules on the named journeys (default: every completed journey).

    A module judges what a walk saved. Walks that are missing are made first, on the
    phone (`walk=False`: never; modules whose walk is missing say "not checked"). `rewalk`
    makes every needed walk again. Every walk starts from the emulator snapshot that is
    set (`snapshot`, the app's own, or the setting), and a walk under a setting follows
    the light walk's moves where it can. Only `results.json` and the scratch walks are
    written; the journey list and its runs are not touched. `warn`: told once, before the
    first walk, when there is no snapshot to start each journey from. `reset`: how the
    app is put back between journeys ("clear" or "snapshot"; default: the setting).
    A result whose walk and module are unchanged is kept; `rejudge`: judge it again.
    A stop asked once the build began also stops the judging. When a walk gave up (the
    model or the phone kept failing), the results returned say how, under `GAVE_UP`."""
    book = read_book(ctx.space)
    if book is None:
        raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")
    # a stop asked during this command's earlier stages (research, source, walk) counts;
    # one asked before the command began is left over
    began = ctx.began or datetime.now(UTC).timestamp()

    def stop_asked() -> bool:
        return ctx.stop_asked_since(began)

    walks_made = 0
    gave_up: list[str] = []
    tools = Tools(llm or ctx.llm(ctx.settings.access_effort), platform=ctx.profile)
    # every way of seeing that is captured, asked for by this command: all of them are
    # kept in one second pass along the route the light walk found
    capture = tuple(dict.fromkeys(p.walk for p in picked if captured_in_walk(p.walk)))
    covered: set[str] = set()
    with running(ctx.space, "build", "Modules run") as activity:

        def walker(kind: str, ids: Sequence[str], plain: Mapping[str, Walked]
                   ) -> Mapping[str, str]:
            # a stop asked for during one walk of this build also stops the walks after it
            nonlocal walks_made
            second = captured_in_walk(kind)
            if second:                           # one pass keeps everything that is captured
                ids = [i for i in ids if i not in covered]
                if not ids:
                    return {}                    # this build's second pass already has it
                covered.update(ids)
                kind = CAPTURE
            walks_made += 1
            if walks_made == 1 and ctx.snapshot_warning(snapshot):
                warn(ctx.snapshot_warning(snapshot))
            activity.step(*walk_step(kind), total=len(ids))
            stopped, left = _walk_for_modules(ctx, kind, ids, plain, serial, llm, device,
                                              snapshot, first=walks_made == 1,
                                              capture=capture if second else (), reset=reset,
                                              began=began)
            if how_ended(stopped) == FAILED:
                gave_up.append(stopped)
            if left:
                activity.note(next(iter(left.values())))
            return left

        results = builder.build(ctx.space, book, picked, modules.rules(), tools, journey_ids,
                                walker if walk else None, rewalk, say, _BuildWatch(activity),
                                rejudge, stop_asked)
        if gave_up:
            results[GAVE_UP] = "; ".join(gave_up)
        return results


def walk_for_modules(ctx: Context, kind: str, journey_ids: Sequence[str],
                     plain: Mapping[str, Walked] | None = None, serial: str = "",
                     llm: LLM | None = None, device: AndroidDevice | None = None,
                     snapshot: str = "", first: bool = True,
                     capture: Sequence[str] = (), reset: str = "") -> dict[str, str]:
    """Walk journeys again, the way `kind` names, and save the walk for modules to judge.

    There are three kinds: the light walk (the agent finds the route, by sight); the
    second pass ("capture": the saved route is followed again and each new screen is kept
    every way `capture` names, with nothing pressed while the phone is switched); and a
    walk a module brings its own way of perceiving to ("by-ear"). Dark mode, larger text,
    another language and what moves by itself are never walks of their own.

    `kind`: "light"; a phone setting ("large-text", "dark": the phone is set that way for
    the walk and put back afterwards); "language=fr" (the app is set to that language and
    put back); or a walk a module brings equipment to ("by-ear": the agent gets only what
    a screen reader says; "motion": each new screen is watched).

    `plain`: the light walk of each journey, where one is saved. A walk that sees the
    journey another way follows its moves instead of asking the model for each one
    (journey_walker.explore.replay); the model decides only where the screen no longer matches.
    Not so for the light walk itself, nor for a walk the agent must find its own way
    through (by ear). In another language, only what the light walk pressed may be pressed.

    The walk starts from the emulator snapshot that is set, puts the app back between
    journeys the way `reset` says (default: the setting), and runs on a scratch copy of
    the journey list in its own folder, so the real list, its statuses and its runs are
    not touched. Returns, for each journey that was not walked, why.

    `capture`: the other ways each new screen of a journey is also kept during this walk
    ("dark", "large-text", "motion", "language=fr"): the phone is switched for a moment,
    the picture taken, and the phone put back, with nothing pressed meanwhile.

    `first`: this is the first walk of the command. An old stop request is cleared for it;
    for a later walk, a stop request means the person asked during the walk before, and
    nothing more is walked."""
    return _walk_for_modules(ctx, kind, journey_ids, plain, serial, llm, device, snapshot,
                             first, capture, reset)[1]


def _walk_for_modules(ctx: Context, kind: str, journey_ids: Sequence[str],
                      plain: Mapping[str, Walked] | None = None, serial: str = "",
                      llm: LLM | None = None, device: AndroidDevice | None = None,
                      snapshot: str = "", first: bool = True,
                      capture: Sequence[str] = (), reset: str = "",
                      began: float = 0.0) -> tuple[str, dict[str, str]]:
    """`walk_for_modules`, and the walk's own account of how it ended. `began`: when the
    build this walk is part of began (a stop asked since then is kept, not cleared as one
    left over from before)."""
    _can_capture(ctx.platform, capture)
    if captured_in_walk(kind):
        raise ConfigError(f"{kind!r} is not walked: the second pass captures it "
                          f"(kind={CAPTURE!r}, capture=[{kind!r}])")
    if kind not in (LIGHT, CAPTURE) and not any(
            m.walk == kind and m.view is not None for m in modules.ALL):
        raise ConfigError(f"unknown walk {kind!r}; known: light, {CAPTURE}, " + ", ".join(
            m.walk for m in modules.ALL if m.view is not None))
    main = read_book(ctx.space)
    if main is None:
        raise ConfigError(f"no journeys yet: run `journey research {ctx.app.id}` first")
    chosen = builder.journeys_of(main, journey_ids)
    plain = plain or {}
    if not first and ctx.stop_requested():
        return STOPPED_BY_PERSON, {j["id"]: STOPPED for j in chosen}
    with BookStore(ctx.space) as real:           # one walk at a time on this app:
        real.open(ctx.app.id, ctx.platform.value)    # an ordinary run holds the same lock
        if first:
            if began and ctx.stop_asked_since(began):    # asked while the build planned
                return STOPPED_BY_PERSON, {j["id"]: STOPPED for j in chosen}
            ctx.clear_stop()                     # only the lock's holder may clear it
        phone = _phone(serial, device, ctx.platform, ctx.app.package(ctx.platform))
        # simulators have no snapshots: every iOS journey starts from cleared data
        named = ctx.snapshot(snapshot) if ctx.platform is Platform.ANDROID else ""
        try:
            stopped = _walk(ctx, kind, chosen, main, plain, phone, llm,
                            named, capture, ctx.reset(reset))
        finally:
            phone.close()
    if how_ended(stopped) == PAUSED:
        # nothing more can be asked of the model for now, so nothing can be judged
        # either: the command ends as paused, and what was walked is kept for next time
        raise PlanLimitError(stopped.removeprefix("paused: "))
    if how_ended(stopped) != DONE:               # it gave up, or a person stopped it
        how = "gave up" if how_ended(stopped) == FAILED else "was stopped"
        walked = {j["id"]: j for j in (read_book(ctx.space.walk(kind)) or {}).get("journeys", [])}
        return stopped, {j["id"]: f"the {kind} walk {how} before this journey ({stopped})"
                         for j in chosen
                         if walked.get(j["id"], {}).get("status") in (None, "proposed")}
    return stopped, {}


def recipes(plain: Mapping[str, Walked]) -> dict[str, Script]:
    """Each journey's light walk as a recipe a later walk can follow. Only a walk that got
    to the journey's end is one: a walk that was blocked has no route to follow."""
    scripts = {}
    for journey_id, walked in plain.items():
        last = walked.steps[-1] if walked.steps else None
        if walked.ended != "completed" or last is None or last.screen is None:
            continue
        moves = tuple(Recorded(screen=s.screen, name=s.name, kind=s.kind, target=s.target,
                               text=s.text, submit=s.submit, direction=s.direction)
                      for s in walked.steps if s.done and s.kind and s.screen is not None)
        scripts[journey_id] = Script(moves=moves, end=last.screen, end_name=last.name,
                                     outcome=walked.outcome)
    return scripts


def build_changed(space: AppSpace, journeys: Sequence[Mapping[str, Any]], now: str,
                  platform: PlatformProfile = ANDROID) -> str:
    """A warning when the app on the phone (`now`) is another build than the one some of
    `journeys` were walked on, or "": a walk that follows those walks may find a screen
    changed, and its findings belong to the new build. Each journey is taken at the light
    walk a new walk follows (its newest, `builder.material`), else at its own run. Runs
    whose build is not recorded, or cannot be read, are left out."""
    if not now:
        return ""
    builds: dict[str, int] = {}
    for journey in journeys:
        try:
            found = builder.material(space, LIGHT, dict(journey), lean=True,
                                     platform=platform)
        except (OSError, ValueError, KeyError, AttributeError):
            found = None
        run_id = found.run if found is not None else str(journey.get("run_id") or "")
        then = builder.build_of_run(space, LIGHT, run_id)
        if then and then != now:
            builds[then] = builds.get(then, 0) + 1
    if not builds:
        return ""
    were = ", ".join(f"{n} on {b}" for b, n in sorted(builds.items()))
    return (f"the app on the phone is build {now}, but some of these journeys were walked "
            f"on another ({were}): screens may have changed, and what this walk finds is "
            f"about {now}")


def _walk(ctx: Context, kind: str, chosen: list[dict[str, Any]], main: dict[str, Any],
          plain: Mapping[str, Walked], phone: AndroidDevice,
          llm: LLM | None, snapshot: str, capture: Sequence[str] = (),
          reset: str = CLEAR) -> str:
    """Make the walk. Returns its own account of how it ended ("" when it ran its course)."""
    scratch = ctx.space.walk(kind)
    scratch.root.mkdir(parents=True, exist_ok=True)
    unwalked = {"status": "proposed", "shots": [], "run_id": "", "outcome": "", "check": "",
                "stopped_by": ""}
    write_json(scratch.book, {**main, "journeys": [{**j, **unwalked} for j in chosen],
                              "phase": "", "phase_detail": ""})
    scratch.events.unlink(missing_ok=True)
    package = ctx.app.package(ctx.platform)
    if snapshot:
        log.info("loading emulator snapshot %s", snapshot)
        phone.load_snapshot(snapshot)
    _ensure_installed(ctx, phone, package, snapshot if reset == SNAPSHOT else "")
    _in_english(phone, package)
    owners = [m for m in modules.ALL if m.walk == kind]
    view = next((m.view for m in owners if m.view is not None), None)
    if isinstance(view, ByEar):          # a reading of its own for this walk, with the
        view = ByEar(ctx.profile)        # names this platform's screen reader uses
    # the light walk is the route itself, and a walk with its own way of perceiving (by
    # ear) is about finding the way: neither follows a recipe. A light walk made again
    # only to capture more of each screen does follow the one that is saved.
    replayer = Replayer(recipes(plain), ctx.profile) if view is None and plain else None
    try:
        variants, watching = _capturing(capture, phone, package)
    except DeviceError as err:
        raise ConfigError(str(err)) from err
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    with BookStore(scratch) as store:
        book = store.open(ctx.app.id, ctx.platform.value)
        record = RunRecord(run_id=run_id, app=ctx.app.id, platform=ctx.platform.value,
                           model=ctx.settings.model, effort=ctx.settings.explore_effort,
                           prompt_version=explore_prompts.VERSION, device=phone.serial,
                           app_version=phone.app_version(package), snapshot=snapshot,
                           extra={"walk": kind, builder.CAPTURED: list(capture)})
        signed_out = _warn_if_signed_in(phone, record)
        _say_deletes_are_refused(snapshot, signed_out, record)
        changed = build_changed(ctx.space, chosen, record.app_version, ctx.profile)
        if changed:
            log.warning(changed)
        guard = guard_for(ctx, package, snapshot, signed_out)
        fresh_phone, reset_kind = _resetting(phone, snapshot, package, reset, guard, record)
        explorer = Explorer(
            llm=llm or ctx.llm(ctx.settings.explore_effort), device=phone,
            verifier=Verifier(llm or ctx.llm()), guard=guard,
            book=book, recorder=Recorder(scratch.run(run_id)),
            quiet=QuietWindow(ctx.settings.quiet_seconds),
            app=ctx.app, platform=ctx.platform, record=record,
            max_moves_per_journey=ctx.settings.max_moves_per_journey,
            max_free_moves=0,                        # only the named journeys, no looking around
            should_stop=ctx.stop_requested, settle_seconds=ctx.settings.settle_seconds,
            view=view,
            probes=(*(m.probe for m in owners if m.probe is not None), *watching),
            variants=variants,
            fixed_list=True, replayer=replayer,      # and nothing is added to the list
            # the agent switches an app's own theme only where it can see the screen:
            # not by ear
            theme="" if view is not None else LIGHT,
            # a pass that follows the light walk starts where it started: what that walk
            # measured of the app's theme holds, and is not found out again move by move
            theme_measured=replayer is not None and bool(plain) and all(
                w.theme == LIGHT and w.theme_seen == LIGHT for w in plain.values()),
            # every journey starts afresh, as in the walk it may follow
            fresh_phone=fresh_phone, reset_kind=reset_kind, starts_clean=bool(snapshot))
        try:
            with applied(phone, LIGHT_MODE):         # the phone is put back whatever happens
                ended = explorer.run()
        finally:
            if replayer is not None:
                record.extra["replayed_moves"] = replayer.replayed
                Recorder(scratch.run(run_id)).save_run(record)
            builder.save_walk(scratch.run(run_id), read_book(scratch) or {"journeys": []})
        return ended.stopped


def _resetting(phone: AndroidDevice, snapshot: str, package: str, reset: str, guard: Guard,
               record: RunRecord) -> tuple[Callable[[], None], str]:
    """How a walk puts the app back between journeys, and which way it is ("clear" or
    "snapshot"). Asked once, after the walk's snapshot was loaded: the runtime permissions
    the app holds now are what a clear grants it again. "snapshot" without a snapshot is
    a clear: there is nothing to load. A walk without a snapshot says so in run.json."""
    kind = SNAPSHOT if reset == SNAPSHOT and snapshot else CLEAR
    granted = phone.granted_permissions(package) if kind == CLEAR else ()
    if not snapshot:
        record.extra["no_snapshot"] = NO_SNAPSHOT
    return _restorer(phone, snapshot, package, kind, guard, granted), kind


def _restorer(phone: AndroidDevice, snapshot: str, package: str, kind: str, guard: Guard,
              granted: tuple[str, ...] = ()) -> Callable[[], None]:
    """How every walk puts the app back as it started, before each journey, then sets
    the light mode the walk is made in again (a snapshot carries the mode it was saved
    in). The explorer opens the app after it.

    - "clear": the app's own data cleared (only the app under test: the guard is asked
      first), and the runtime permissions it held at the walk's start (`granted`) granted
      again. What its onboarding sets comes back through the onboarding recipe
      (journey_walker.explore.onboarding); other settings the snapshot had are lost.
    - "snapshot": the snapshot loaded again (which waits for the phone to come back), and
      the app seen to be there.

    Either way the language is asked again afterwards (the check a walk starts with): a
    journey can switch the app's language, and no later journey is walked in it.

    The one place this is done, for every kind of walk: the light walk, the second pass, a
    walk by ear. Raises DeviceError (NotRestoredError when the app is gone, or may not be
    cleared); the walk then ends, and nothing more is pressed on that phone."""

    def put_back() -> None:
        if kind == SNAPSHOT:
            log.info("loading emulator snapshot %s again", snapshot)
            phone.load_snapshot(snapshot)
            if not phone.installed(package):
                raise NotRestoredError(f"{package} is not on {phone.serial} after the "
                                       f"snapshot {snapshot!r} was loaded again")
        else:
            verdict = guard.check_reset(package)
            if not verdict.ok:
                raise NotRestoredError(verdict.reason)
            log.info("clearing the data of %s", package)
            phone.clear_app_data(package, granted)
        # A journey may have set the app to another language, and the guard reads
        # English. The app is set to follow the phone again; if that does not make it
        # English, nothing more is walked.
        if not_english(phone, package):
            log.info("setting %s back to the phone's language", package)
            phone.set_app_language(package, "")
            problem = not_english(phone, package)
            if problem:
                raise NotRestoredError(problem)
        phone.set_night_mode(for_android(LIGHT_MODE).night)
        # what was typed in the last journey is not on the phone any more, so it no
        # longer excuses a row that shows it
        guard.forget_typed()
    return put_back


def save_snapshot(name: str, serial: str = "", device: AndroidDevice | None = None) -> None:
    """Save the emulator as it is now, for walks to start from."""
    phone = device or AndroidDevice(serial=serial)
    try:
        phone.save_snapshot(name)
    finally:
        phone.close()


def snapshots(serial: str = "", device: AndroidDevice | None = None) -> list[str]:
    """The emulator's saved snapshots."""
    phone = device or AndroidDevice(serial=serial)
    try:
        return phone.snapshots()
    finally:
        phone.close()


def lessons(ctx: Context, run_id: str = "", llm: LLM | None = None) -> Reflection:
    """Look at a run's own records for what they say about journey itself, and file each
    suggestion for a person to decide on. Nothing is changed in journey here.

    Only suggestions that would help on any app are filed. One that names the app that
    was tested is about that app; it comes back in `left_out` and is not filed."""
    run_space = ctx.space.run(run_id) if run_id else ctx.space.latest_run()
    if run_space is None:
        raise ConfigError(f"no run yet: `journey explore {ctx.app.id}` first")
    signals = collect(read_book(ctx.space), read_steps(run_space),
                      read_events(ctx.space, 5000))
    sighting = {"app": ctx.app.id, "platform": ctx.platform.value,
                "run_id": run_space.root.name,
                "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    found = reflect(llm or ctx.llm(), ctx.app.name, signals, sighting,
                    own=(ctx.app.android_package, ctx.app.ios_bundle))
    book = LessonBook(ctx.workspace.lessons)
    on_file = {x.id for x in book.all()}
    filed = [book.file(lesson) for lesson in found.lessons]
    return Reflection(filed, found.left_out, again=[x.id for x in filed if x.id in on_file])


GROUPS = "report-groups.json"        # which findings are the same problem, as last sorted


def merge_repeats(ctx: Context, problems: Sequence[wcag21.Problem], rules: wcag21.Rules,
                  ask: bool = True, llm: LLM | None = None
                  ) -> tuple[list[wcag21.Problem], str]:
    """The problems with repeats put together, and why not when they were not ("" when they
    were, or there was nothing to put together). The model is asked once (`ask`); its answer
    is kept with the app, and used again as long as it covers what was found."""
    listed = wcag21.reported(problems, rules)
    if not wcag21.worth_asking(listed, rules):
        return list(problems), ""
    path = ctx.space.root / GROUPS
    groups = _saved_groups(path)
    if not wcag21.fits(groups, listed):
        if not ask:
            return list(problems), "the same problem may be listed more than once"
        try:
            reply = ask_with_retry(llm or ctx.llm(), Request(
                system=wcag21.SYSTEM, prompt=wcag21.question(listed, rules),
                schema=wcag21.SCHEMA))
        except LLMError as err:
            return list(problems), f"repeats were not put together ({err})"
        groups = wcag21.groups_of(reply.data, listed)
        named = {k for g in groups for k in g.keys}
        # one it left out stands alone, and is not asked about again
        groups += [wcag21.Group("", (k,)) for p in listed
                   if (k := wcag21.key(p)) not in named]
        write_json(path, {"cost_usd": reply.cost_usd, "groups": [
            {"title": g.title, "findings": [list(k) for k in g.keys]} for g in groups]})
    return wcag21.merged(problems, groups, rules), ""


def _saved_groups(path: Path) -> list[wcag21.Group]:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))["groups"]
        return [wcag21.Group(str(g["title"]), tuple((str(a), str(b), str(c))
                                                    for a, b, c in g["findings"]))
                for g in saved]
    except (OSError, ValueError, KeyError, TypeError):
        return []                                # none, or unreadable: sorted again


def read_source(ctx: Context) -> SourceMap:
    """The app's source map (source.json). A damaged one, or one in a format this version
    cannot read, is a ConfigError that says to count the source again."""
    try:
        return SourceMap.from_dict(json.loads(ctx.space.source.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        raise ConfigError(f"{ctx.space.source} cannot be read ({type(err).__name__}: {err}); "
                          f"count the source again: `journey analyze {ctx.app.id}`") from None


def finish_run(ctx: Context, run_id: str) -> Coverage | None:
    """Coverage and the report for a run (also usable on a run that was interrupted). The
    run's own coverage is saved with it; the report shows the app's, all walks together."""
    run_space = ctx.space.run(run_id)
    coverage = None
    try:
        source = read_source(ctx) if ctx.space.source.exists() else None
    except ConfigError as err:           # the walk is done: it still gets its report
        log.warning("no coverage for this run: %s", err)
        source = None
    if source is not None:
        coverage = measure(source, seen_from_steps(read_steps(run_space), source,
                                                   run_space.root))
        write_json(run_space.coverage, coverage.to_dict())
    write_report(run_space.report, app_state(ctx.workspace, ctx.app, ctx.platform,
                                             judged_on=judged_on))
    return coverage


def affected(ctx: Context, files: Sequence[str] = (), between: str = "") -> Affected:
    """The walked journeys a change can touch: `files` changed (relative to the top of the
    app's repository), or the files that differ `between` two versions (A..B) in the app's
    source, read with git and never changed. Read only, offline: nothing is walked."""
    if not ctx.space.source.exists():
        raise ConfigError(f"no source map yet: `journey analyze {ctx.app.id}` first")
    source = read_source(ctx)
    prefix = ctx.app.source_subdir
    if between and ".." not in between:          # one version alone: what would it differ from?
        raise ConfigError(f"--diff needs two versions, A..B (or A...B), not {between!r}")
    if between:
        files, prefix = changed_files(_code_folder(ctx, source), between)
    else:
        files = _inside_code(ctx, source, files)
    runs = walk_runs(ctx.space)
    if not runs:
        raise ConfigError(f"no walk yet: `journey explore {ctx.app.id}` first")
    walked: dict[str, set[str]] = {}
    for run in runs:
        steps = read_steps(run)
        for journey_id, screens in screens_by_journey(
                steps, seen_from_steps(steps, source, run.root)).items():
            walked.setdefault(journey_id, set()).update(screens)
    return affected_by(source, files, walked, prefix)


def _inside_code(ctx: Context, source: SourceMap, files: Sequence[str]) -> list[str]:
    """The files given, each full path (/home/.../app/src/X.kt) made relative to the code
    the source map was read from, as the map writes its files. A path elsewhere, or one
    given when the code is not on this machine, is left as it was."""
    if not any(Path(f.strip()).is_absolute() for f in files):
        return list(files)
    try:
        code = _code_folder(ctx, source).resolve()
    except ConfigError:
        return list(files)
    out = []
    for file in files:
        path = Path(file.strip()).resolve() if Path(file.strip()).is_absolute() else None
        inside = path is not None and path.is_relative_to(code)
        out.append(path.relative_to(code).as_posix() if path is not None and inside else file)
    return out


def _code_folder(ctx: Context, source: SourceMap) -> Path:
    """The folder the source map was read from, to ask git about: where the map says, else
    the app's own folder or the clone journey made of its repository."""
    repo = ctx.app.repo(ctx.platform)
    checkout = (local_folder(repo) or ctx.workspace.checkout(repo)) if repo else None
    for folder in (*([Path(source.root)] if source.root else []),
                   *([checkout / ctx.app.source_subdir] if checkout is not None else [])):
        if folder.is_dir():
            return folder
    raise ConfigError(f"the source of {ctx.app.id} is not on this machine: "
                      f"`journey analyze {ctx.app.id}` gets it, or give the files with --files")


# ---- what a command tells journey about itself (journey.telemetry) --------------------
# The facts are gathered here, from the run's own records, and handed to telemetry as
# plain numbers: the telemetry part never reads a book, a step log or a lesson signal.
def _began_since(started_at: str, since: float) -> bool:
    try:
        began = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    if began.tzinfo is None:             # a time without a zone is UTC, as journey writes it
        began = began.replace(tzinfo=UTC)
    return began.timestamp() >= since - 1        # a run's time is kept to the second


def _seconds_between(start: str, end: str) -> float:
    try:
        return max(0.0, (datetime.fromisoformat(end.replace("Z", "+00:00"))
                         - datetime.fromisoformat(start.replace("Z", "+00:00"))).total_seconds())
    except ValueError:
        return 0.0


def _source_summary(ctx: Context) -> dict[str, Any]:
    try:
        data = json.loads(ctx.space.source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def run_summary(ctx: Context, command: str, app_label: str,
                since: float | None = None) -> telemetry.RunSummary | None:
    """The latest run of `ctx`'s app, counted: moves, cost, time, how its journeys ended,
    the lesson signals' ids and counts (never their examples), the source's scope counts.
    With `since` (when this command's walk began, in epoch seconds), None if the latest run
    began before it: a walk that failed before making its run folder has no run, and an
    older run is not to be counted as this command's."""
    run = ctx.space.latest_run()
    if run is None or not run.meta.exists():
        return None
    meta = json.loads(run.meta.read_text(encoding="utf-8"))
    if since is not None and not _began_since(str(meta.get("started_at", "")), since):
        return None
    steps = read_steps(run)
    book = read_book(ctx.space)
    journeys = [j for j in (book or {}).get("journeys", []) if j.get("status") != "removed"]
    reads = (meta.get("extra") or {}).get("screen_reads") or {}
    signals = collect(book, steps, read_events(ctx.space, 5000))
    return telemetry.RunSummary(
        command=command, app=app_label, platform=ctx.platform.value,
        toolkit=ctx.app.framework, ended=how_run_ended(str(meta.get("stopped", ""))),
        model=str(meta.get("model", "")), effort=str(meta.get("effort", "")),
        prompt_versions=(str(meta.get("prompt_version", "")), research_prompts.VERSION),
        moves=int(meta.get("moves", len(steps))),
        cost_usd=round(sum(float(s.get("cost_usd") or 0) for s in steps), 4),
        seconds=_seconds_between(str(meta.get("started_at", "")),
                                 str(meta.get("finished_at", ""))),
        screen_read_median_s=float(reads.get("median_s", 0.0)),
        screen_read_p90_s=float(reads.get("p90_s", 0.0)),
        journeys=dict(Counter(str(j.get("status", "")) for j in journeys)),
        stop_reasons=dict(Counter(str(j["stopped_by"]) for j in journeys
                                  if j.get("stopped_by"))),
        source=dict(_source_summary(ctx).get("summary") or {}),
        signals=tuple({"id": s.id, "count": s.count, "total": s.total} for s in signals))


def score_summary(ctx: Context, app_label: str) -> telemetry.Score | None:
    """The app's numbers against its answer key, when a person has written one."""
    key, book = score.read_key(ctx.space.answer_key), read_book(ctx.space)
    if key is None or book is None:
        return None
    s = score.score(key, book, score.second_looks(read_events(ctx.space, 1_000_000)))
    return telemetry.Score(app=app_label, platform=ctx.platform.value,
                           precision=s.precision, recall=s.recall,
                           check_accuracy=s.check_accuracy, judged=s.judged, real=s.real,
                           missed=s.missed, to_judge=s.to_judge)


def reader_gap(ctx: Context) -> telemetry.ReaderGap | None:
    """How much the source reader for the app's toolkit left unread (counts only)."""
    found = _source_summary(ctx)
    notes = len(found.get("notes") or [])
    unseen = int((found.get("summary") or {}).get("screens_unseen", 0))
    if not notes and not unseen:
        return None
    return telemetry.ReaderGap(toolkit=ctx.app.framework, platform=ctx.platform.value,
                               notes=notes, screens_unseen=unseen)


SOURCE_COUNTS = ("screens", "paths", "screens_in_scope", "paths_in_scope", "screens_sign_in",
                 "screens_internal", "screens_unlinked", "screens_safety", "screens_unseen")


def benchmark(workspace: Workspace) -> telemetry.Benchmark:
    """`make bench`, read only and offline: the source counts of every built-in app's saved
    source map, and the numbers of every answer key that found fault somewhere. Nothing is walked,
    cloned or asked of a model, and nothing in the workspace is changed."""
    sources, scores = [], []
    for app in all_apps():                       # the built-in list only: never your own
        for platform in Platform:
            ctx = Context(Settings(home=workspace.home), workspace, app, platform)
            summary = _source_summary(ctx).get("summary") or {}
            if summary:
                sources.append({"app": app.id, "platform": platform.value,
                                **{k: int(summary.get(k, 0)) for k in SOURCE_COUNTS}})
            scored = score_summary(ctx, app.id)
            # a key with no "no" in it would score 100% whatever journey did: it tests nothing
            if scored is not None and (scored.real < scored.judged or scored.missed):
                scores.append(telemetry.redact.body("score", asdict(scored)))
    return telemetry.Benchmark(sources=tuple(sources), scores=tuple(scores))
