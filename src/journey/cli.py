"""The `journey` command. Thin on purpose: it parses arguments, calls the pipeline, prints."""

import argparse
import json
import logging
import signal
import sys
import time
import traceback
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from a11y_lens import modules
from a11y_lens.module import LIGHT, Result, Shot, Tools
from journey_core.book import read_book, read_events
from journey_core.errors import JourneyError, PlanLimitError
from journey_core.workspace import Workspace

from journey import (
    __version__,
    builder,
    builds,
    checkup,
    pipeline,
    score,
    scorecard,
    telemetry,
    wcag21,
)
from journey.activity import DONE, FAILED, PAUSED, STOPPED, how_ended, live, phone_in_use, running
from journey.activity import read as read_activity
from journey.catalog import Platform, all_apps, find_app
from journey.config import RESETS, TELEMETRY_LEVELS, Settings, load_settings
from journey.doctor import run_checks
from journey.lessons import Decision, LessonBook
from journey.live import app_state
from journey.live.server import serve
from journey.live.terminal import render, watch


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="journey",
        description="Find a mobile app's user journeys from public information, then walk "
                    "them in the real app with an AI agent.")
    parser.add_argument("--version", action="version",
                        version=f"journey {__version__}, created by Mayuresh Raut (Apache-2.0)")
    parser.add_argument("-v", "--verbose", action="store_true", help="more log output")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("apps", help="list the apps journey knows")
    sub.add_parser("doctor", help="check that this machine is ready")
    _add_parser(sub)

    def app_command(name: str, text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=text)
        p.add_argument("app", help="app id, name, Android package or iOS bundle")
        p.add_argument("--platform", choices=[p.value for p in Platform], default="android")
        return p

    app_command("research", "stage 1: user journeys from public information")
    analyze = app_command("analyze", "stage 2: count screens and paths in the source code")
    analyze.add_argument("--source", type=Path, default=None,
                         help="an existing checkout to read (default: clone the repository)")
    analyze.add_argument("--version-tag", default="",
                         help="app version to match a git tag against when cloning")
    explore = app_command("explore", "stage 3: the AI agent walks the journeys on a device")
    for p in (explore, app_command("run", RUN_HELP)):
        p.add_argument("--serial", default="", help="emulator serial (default: the only one)")
        p.add_argument("--snapshot", default="",
                       help="emulator snapshot to start from (default: the app's own in "
                            "apps.toml, else JOURNEY_SNAPSHOT)")
        p.add_argument("--rewalk", action="store_true",
                       help="walk every journey again, not only the new ones")
        _reset_flag(p)
        p.add_argument("--capture", default="", metavar="LIST",
                       help="what else is kept of each new screen during the walk, so the "
                            "modules need no second pass: dark, large-text, motion, "
                            "language=CODE (default: nothing; `journey build` makes a "
                            "second pass for what its modules need)")
        if p is not explore:
            p.add_argument("--source", type=Path, default=None)
    explore.add_argument("--journey", action="append", default=[],
                         help="walk only this journey (its id; may be given more than once), "
                              "again even when it was walked")
    touched = app_command("affected", "which walked journeys a change to the code can touch")
    given = touched.add_mutually_exclusive_group(required=True)
    given.add_argument("--files", nargs="+", default=[], metavar="PATH",
                       help="changed files, relative to the top of the app's repository")
    given.add_argument("--diff", default="", metavar="A..B",
                       help="the files that differ between two versions of the app's source "
                            "(git diff --name-only, read only)")
    touched.add_argument("--json", action="store_true", help="print the answer as JSON")
    app_command("status", "print the journey list once")
    app_command("watch", "show the journey list live in the terminal")
    app_command("report", "rebuild coverage and the report of the latest run")
    app_command("stop", "ask the running stage to stop cleanly")
    app_command("reflect", "suggest changes to journey itself from the latest run's records")
    _module_commands(sub, app_command)
    scoring = app_command("score", "how right journey was, against an answer key a person "
                                   "wrote (answer_key.json)")
    scoring.add_argument("--init", action="store_true",
                         help="write or extend the answer key for a person to fill in")
    scoring.add_argument("--fill", action="store_true",
                         help="answer the open questions of the answer key one at a time")
    scoring.add_argument("--json", action="store_true", help="print the score as JSON")
    snap = sub.add_parser("snapshot", help="save the emulator as it is now, for every walk "
                                           "to start from; or list its snapshots")
    snap.add_argument("action", choices=["save", "list"])
    snap.add_argument("name", nargs="?", default="", help="for save: the snapshot's name")
    snap.add_argument("--serial", default="", help="emulator serial (default: the only one)")
    review = sub.add_parser("lessons", help="list the suggested changes to journey, or decide "
                                            "on one (nothing is applied automatically)")
    review.add_argument("decision", nargs="?", choices=["accept", "reject", "done"],
                        help="omit to list the lessons")
    review.add_argument("lesson", nargs="?", help="the lesson's id")
    review.add_argument("--note", default="", help="why")
    dash = sub.add_parser("serve", help="the live dashboard (local web page)")
    dash.add_argument("--port", type=int, default=8787)
    _telemetry_commands(sub)
    return parser


def _telemetry_commands(sub: Any) -> None:
    """The commands about what journey records of its own use (docs/TELEMETRY.md)."""
    sub.add_parser("usage", help="totals of what journey recorded of its own use, here")
    share = sub.add_parser("share", help="what journey records and sends of its own use, and "
                                         "where (nothing is sent unless you set it up)")
    share.add_argument("--preview", action="store_true",
                       help="print exactly what would be sent, as OpenTelemetry JSON")
    share.add_argument("--level", choices=["1", "2"], default="",
                       help="preview at this level (default: yours, else 1)")
    share.add_argument("--last", type=int, default=10, metavar="N",
                       help="preview the last N recorded events (default 10)")
    bench = sub.add_parser("bench", help="offline benchmark: source counts of the built-in "
                                         "apps' saved source maps and the answer keys' scores")
    bench.add_argument("--out", type=Path, default=Path("bench/results.json"),
                       help="where to write the results (default bench/results.json)")


STAGES = ("research", "source", "walk")


def _reset_flag(p: argparse.ArgumentParser) -> None:
    p.add_argument("--reset", choices=RESETS, default="",
                   help="how the app is put back between journeys: clear its data, or load "
                        "the snapshot again (default: JOURNEY_RESET, else clear)")


def _module_commands(sub: Any, app_command: Callable[[str, str],
                                                     argparse.ArgumentParser]) -> None:
    """The commands of the modules (a11y_lens.modules) and the builder (journey.builder)."""
    listing = sub.add_parser("modules", help="list the modules: what each finds out, what "
                                             "it needs, and how to pick it")
    listing.add_argument("--json", action="store_true", help="print the list as JSON")
    build = app_command("build", "run the modules you pick on an app's walked journeys")
    build.add_argument("--with", dest="picked", default="", metavar="LIST",
                       help="what to run, separated by commas: module names (see `journey "
                            "modules`), each optionally with a walk after a colon "
                            "(colours:dark, localization:fr). Default: the modules that "
                            "judge the light walk, so the phone is not needed again. `all` "
                            "adds the ones that need a second pass on the phone; opt-in "
                            "modules (by-ear, localization) run only when named. "
                            "The stages research, source and walk may be listed too; they "
                            "run first")
    build.add_argument("--journey", action="append", default=[],
                       help="a journey's id (may be given more than once; default: every "
                            "completed journey)")
    build.add_argument("--serial", default="", help="emulator serial (default: the only one)")
    build.add_argument("--rewalk", action="store_true",
                       help="make every walk the modules need again, even when one is saved")
    build.add_argument("--rejudge", action="store_true",
                       help="judge every result again, even one whose walk and module are "
                            "unchanged since it was judged")
    build.add_argument("--no-walk", action="store_true",
                       help="never touch the phone: judge saved walks only")
    build.add_argument("--snapshot", default="",
                       help="emulator snapshot every walk starts from (default: the app's "
                            "own in apps.toml, else JOURNEY_SNAPSHOT)")
    _reset_flag(build)
    card = app_command("scorecard", "the accessibility findings laid against the WCAG 2.2 rules")
    card.add_argument("--json", action="store_true", help="print it as JSON")
    card.add_argument("--save", type=Path, default=None, help="write it to this file as Markdown")
    law = app_command("wcag", "a WCAG 2.1 AA report to hand to someone: all 50 rules, what was "
                              "found, and what a person must still check")
    law.add_argument("--save", type=Path, default=None, metavar="FILE",
                     help="where to write it: .html (one file, pictures inside), .md or .json "
                          "(default: wcag-2.1-aa.html in the app's folder)")
    law.add_argument("--merge", action="store_true",
                     help="ask the model which findings are the same problem on other "
                          "screens, and list each once (`journey check` does this itself)")
    one = sub.add_parser("use", help="one module on one screenshot from anywhere (no app, "
                                     "no walk, no phone)")
    one.add_argument("module", help="the module's name (see `journey modules`)")
    one.add_argument("--png", type=Path, required=True, help="the screenshot")
    one.add_argument("--tree", type=Path, default=None,
                     help="the screen's elements as a walk saved them (shots/0001.json)")
    one.add_argument("--want", default="", help="reader: something to find on the screen by ear")
    one.add_argument("--language", default="",
                     help="localization: the language the screen should be in (fr, ar, pt-BR)")
    one.add_argument("--json", action="store_true", help="print the result as JSON")


def _end_like_ctrl_c() -> None:
    """A closed terminal or a plain `kill` ends a command the way Ctrl-C does, so what it
    was in the middle of is undone on the way out: a setting switched on the phone is put
    back, and the record of the command says it was stopped."""
    def interrupt(signum: int, frame: object) -> None:
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGHUP"):
        number = getattr(signal, name, None)             # SIGHUP is not on every system
        if number is not None:
            try:
                signal.signal(number, interrupt)
            except ValueError:                           # not the main thread: leave it
                return


def main(argv: Sequence[str] | None = None) -> int:
    given = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(given)
    _end_like_ctrl_c()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    started, code, failure = time.monotonic(), 1, None
    try:
        code, failure = _guarded(args)
    except Exception as err:                 # a crash: recorded (type and frames), raised
        failure = err
        raise
    finally:
        try:
            _record_use(args, given, code, time.monotonic() - started, failure)
        # bookkeeping never fails a command, nor does Ctrl-C while it is being done:
        # no traceback, and the command's own exit code
        except (Exception, KeyboardInterrupt) as err:
            logging.getLogger(__name__).debug("telemetry: %s", type(err).__name__)
    return code


def _guarded(args: argparse.Namespace) -> tuple[int, BaseException | None]:
    """The command's exit code, and the error it ended with (if one is worth counting)."""
    try:
        return _dispatch(args), None
    except PlanLimitError as err:            # paused, not broken: run it again later
        print(f"journey: paused: {err}", file=sys.stderr)
        return 3, None
    except JourneyError as err:
        print(f"journey: {err}", file=sys.stderr)
        return 2, err
    except KeyboardInterrupt:
        print("journey: interrupted", file=sys.stderr)
        return 130, None


def _dispatch(args: argparse.Namespace) -> int:
    settings = load_settings()
    workspace = Workspace(settings.home)
    if args.command in WORKSPACE_COMMANDS:
        return WORKSPACE_COMMANDS[args.command](settings, workspace, args)
    app = find_app(args.app, workspace.catalog)
    ctx = pipeline.Context(settings, workspace, app, Platform(args.platform))
    return APP_COMMANDS[args.command](ctx, args) or 0


def exit_code(stopped: str) -> int:
    """What a stage's own account of how it ended means for a script: 0 it ran its course
    (or a person stopped it), 3 it paused at the plan's limit and can be run again later,
    1 it gave up: the model or the phone kept failing, or the app showed a sign-in wall
    at its first screens and no journey was walked."""
    return {PAUSED: 3, FAILED: 1}.get(how_ended(stopped), 0)


def ran_its_course(stopped: str) -> bool:
    """The stage finished, so the stage after it may start. A stage a person stopped is
    not a failure (exit code 0), and it is not a go-ahead either: `journey stop` ends the
    command, not just the stage it happened to be in."""
    return how_ended(stopped) == DONE


def _why_not(stopped: str) -> str:
    return "was stopped" if how_ended(stopped) == STOPPED else "did not finish"


# ---- commands about the whole workspace --------------------------------------------
def _apps(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    for app in all_apps(workspace.catalog):
        mine = "  (yours)" if app.own else ""
        print(f"{app.id:16} {app.name:16} {app.framework:22} account: {app.account}{mine}")
    if not workspace.catalog.exists():
        print(f"\nadd your own apps in {workspace.catalog} (see docs/APPS.md)")
    return 0


def _add_parser(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """The two commands that take an app's build: `add` and `check`."""
    _check_parser(sub)
    add = sub.add_parser("add", help="keep an app's build (a file, or the newest free one "
                         "from a store) so journey can install it")
    add.add_argument("build", help="an .apk/.apks/.xapk/.apkm file, a folder of splits, an "
                     ".ipa or a built .app; with --from, the app's package or bundle id")
    add.add_argument("--from", dest="store", default="",
                     help="f-droid, apk-pure or google-play (Android); app-store (iOS, "
                          "needs your own ipatool sign-in; such a build is kept and can be "
                          "installed on an iPhone, but walks on an iPhone are switched off "
                          "for now). See docs/APPS.md")
    add.add_argument("--platform", choices=[p.value for p in Platform], default=None,
                     help="only needed to check: the store or the file tells the platform")


def _add(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    added = builds.add(workspace, args.build, store=args.store,
                       platform=Platform(args.platform) if args.platform else None)
    b = added.build
    ios = b.platform.value == "ios"
    print(f"kept {b.app_id} {b.release} ({b.framework}) from {b.source or 'a file'}")
    if note := b.extra.get("note"):
        print(f"note: {note}")
    print(f"{'added' if added.new else 'joined to' if added.joined else 'known as'} "
          f"{added.app.id!r}{f' in {workspace.catalog}' if added.new or added.joined else ''}")
    if builds.iphone_only(b):
        print("this build runs on a real iPhone only, and walks on an iPhone are switched off "
              "for now. To walk the app, add a build made for the simulator (a .app)")
    else:
        print(f"a walk installs it when the phone lacks the app or has an older one: "
              f"journey run {added.app.id}{' --platform ios' if ios else ''}")
    return 0


def _doctor(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    checks = run_checks(settings)
    for check in checks:
        mark = "FIX " if not check.ok else "note" if check.note else "ok  "
        print(f"{mark} {check.name}: {check.detail}")
    return 0 if all(c.ok for c in checks) else 1


def _serve(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    if not workspace.home.is_dir():
        print(f"note: {workspace.home} does not exist yet, so the page is empty (another "
              "workspace? set JOURNEY_HOME, or run from the folder that holds it)",
              file=sys.stderr)
    serve(workspace, args.port, modules.catalogue(), pipeline.WALKS_ABOUT,
          pipeline.judged_on)
    return 0


# ---- commands about one app ----------------------------------------------------------
def _research(ctx: pipeline.Context, args: argparse.Namespace) -> int:
    return exit_code(_researched(ctx))


def _researched(ctx: pipeline.Context) -> str:
    """Run research, say how it went, and return its own account of how it ended."""
    done = pipeline.research(ctx)
    print(f"research: {done.journeys} journeys after {done.rounds} rounds "
          f"({done.probes} probes); {done.stopped}")
    return str(done.stopped)


def _analyze(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    source = pipeline.analyze_source(ctx, args.source, args.version_tag)
    args.counted = True
    print(_source_line(source.summary()))
    for note in source.notes:
        print(f"  note: {note}")


def _explore(ctx: pipeline.Context, args: argparse.Namespace) -> int:
    _warn_without_snapshot(ctx, args)
    args.walked, args.walk_began = True, time.time()
    result = pipeline.explore(ctx, args.serial, args.snapshot, args.rewalk,
                              capture=_capture(args), reset=args.reset,
                              journey_ids=tuple(getattr(args, "journey", ())))
    print(f"explore: {result.moves} moves; {result.stopped}")
    return exit_code(result.stopped)


AFFECTED_NOTE = ("Only screens are followed: a change outside them (shared code, networking, "
                 "layouts, strings) can touch journeys this cannot see.")


def _affected(ctx: pipeline.Context, args: argparse.Namespace) -> int:
    found = pipeline.affected(ctx, args.files, args.diff)
    book = read_book(ctx.space) or {}
    listed = [j for j in book.get("journeys", [])
              if j["id"] in found.journeys and j.get("status") != "removed"]
    command = " ".join([f"journey explore {ctx.app.id}",
                        *(f"--journey {j['id']}" for j in listed)])
    if args.json:
        print(json.dumps({**found.to_dict(), "command": command if listed else "",
                          "note": AFFECTED_NOTE}, indent=2))
        return 0
    where = {screen: file for file, screens in found.files.items() for screen in screens}
    changed = len(found.files) + len(found.unmatched)
    print(f"{len(listed)} walked journeys can be touched by {changed} changed files")
    for j in listed:
        print(f"  {j['name']}  id: {j['id']}")
        for screen in found.journeys[j["id"]]:
            print(f"    {screen}  ({where[screen]})")
    if found.not_walked:
        print(f"changed screens no walk showed: {', '.join(found.not_walked)}")
    if found.unmatched:
        print(f"files that define no known screen ({len(found.unmatched)}):")
        print("\n".join(f"  {file}" for file in found.unmatched))
    print(AFFECTED_NOTE)
    if listed:
        print(f"\nWalk them again:\n  {command}")
    return 0


def _warn_without_snapshot(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    """One line before a walk with no snapshot to start each journey from."""
    line = ctx.snapshot_warning(args.snapshot)
    if line:
        print(line, file=sys.stderr)


def _capture(args: argparse.Namespace) -> tuple[str, ...]:
    """What `--capture` names. A wrong name is refused here, by whoever asks first."""
    return pipeline.capture_names(getattr(args, "capture", ""))


def _snapshot(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    if args.action == "list":
        names = pipeline.snapshots(args.serial)
        print("\n".join(names) if names else "this emulator has no snapshots yet")
        return 0
    if not args.name:
        raise JourneyError("which name? `journey snapshot save NAME`")
    busy = phone_in_use(workspace.home)
    if busy:                             # a snapshot taken mid-walk keeps a half-walked app
        raise JourneyError(f"the {busy} is still running: wait for it to end, or "
                           "`journey stop` it, then save the snapshot")
    pipeline.save_snapshot(args.name, args.serial)
    print(f"saved the emulator as it is now as {args.name!r}. To start every walk from it: "
          f"export JOURNEY_SNAPSHOT={args.name} (or put snapshot = \"{args.name}\" under the "
          "app in apps.toml)")
    return 0


# `journey run` finds, counts and walks. It asks no module anything, and says so: in its
# help, and in the line it ends with, which names the command that does.
RUN_HELP = ("all three stages, then the report. It does not run the accessibility "
            "checks: `journey build APP` does, afterwards")
RUN_NEXT = ("run: the journeys are found and walked; the accessibility checks have not "
            "been run. Next: journey build {app}")


def _run(ctx: pipeline.Context, args: argparse.Namespace) -> int:
    """All three stages, one after the other. On iOS the walk drives a simulator."""
    walks = True
    if walks:                            # before research, which is the part that costs
        _capture(args)                   # a wrong --capture ends the command here
        pipeline.check_phone(ctx, args.serial, args.snapshot)
    source = args.source is not None or bool(ctx.app.repo(ctx.platform))
    steps = [pipeline.RESEARCH, *([pipeline.SOURCE] if source else []),
             *([pipeline.EXPLORE, pipeline.WRAP] if walks else [])]
    with running(ctx.space, "run", "Full run", steps) as activity:
        done = pipeline.research(ctx)
        print(f"research: {done.journeys} journeys; {done.stopped}")
        if not source:
            print("source: skipped (no repository for this app, so no coverage numbers)")
        elif how_ended(done.stopped) == STOPPED:
            print("source: not counted, because research was stopped")
        else:
            activity.step(pipeline.SOURCE[0])
            print(_source_line(pipeline.analyze_source(ctx, args.source).summary()))
            args.counted = True
        if not ran_its_course(done.stopped):
            print(f"walk: not started, because research {_why_not(done.stopped)}")
            return exit_code(done.stopped)
        if not walks:
            print("walk: skipped (the explorer drives Android today; iOS is counted from "
                  "source only)")
            return 0
        code = _explore(ctx, args)
        print(RUN_NEXT.format(app=ctx.app.id))
        return code


def _status(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    print(render(app_state(ctx.workspace, ctx.app, ctx.platform)))


def _watch(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    watch(lambda: app_state(ctx.workspace, ctx.app, ctx.platform))


def _report(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    run = ctx.space.latest_run()
    if run is None:
        raise JourneyError("no run yet: `journey explore` first")
    pipeline.finish_run(ctx, run.root.name)
    print(f"report: {run.report}")


def _modules(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    if args.json:
        print(json.dumps(modules.catalogue(), indent=2))
        return 0
    for m in modules.ALL:
        takes = [w for w in m.walks if w != m.walk]
        value = m.walk.endswith("=")
        print(f"{m.key + (':CODE' if value else ''):18} {m.label}")
        print(f"{'':18} {m.about}")
        print(f"{'':18} for {m.who}")
        print(f"{'':18} judges: "
              + " and ".join(x for x in ("walked journeys" if m.judge else "",
                                         "single screenshots" if m.judge_shot else "") if x)
              + f"; walk: {m.walk + 'CODE' if value else m.walk}"
              + (f" (also {', '.join(f'{m.key}:{w}' for w in takes)})" if takes else "")
              + ("" if m.uses_model else "; judged in code, no model")
              + ("; opt-in: runs only when named" if m.opt_in else
                 "; runs by default" if m.walk == LIGHT else "; part of `all`"))
    print("\nThe walks a module can judge:")
    for walk, about in pipeline.WALKS_ABOUT.items():
        print(f"  {walk + ('=CODE' if walk == 'language' else ''):16} {about}")
    print("\nRun the default ones:           journey build APP"
          "\nRun some on an app's journeys:  journey build APP --with reader,colours:dark"
          "\nRun one on one screenshot:      journey use colours --png shot.png")
    return 0


def _build(ctx: pipeline.Context, args: argparse.Namespace) -> int:
    names = [n.strip() for n in args.picked.split(",") if n.strip()]
    stages = [n for n in names if n in STAGES]
    rest = ",".join(n for n in names if n not in STAGES)
    # a wrong name fails before any stage; stages alone run no module
    picked = modules.picks(rest) if rest or not stages else []
    ended = ""                           # how the last stage ended, in its own words
    named = {"research": pipeline.RESEARCH, "source": pipeline.SOURCE, "walk": pipeline.EXPLORE}
    steps = [named[stage] for stage in STAGES if stage in stages]
    with running(ctx.space, "build", "Modules run" if picked else "Stages",
                 steps) as activity:
        if "research" in stages:
            ended = _researched(ctx)
        if "source" in stages and how_ended(ended or "done") != STOPPED:
            activity.step(pipeline.SOURCE[0])
            print(_source_line(pipeline.analyze_source(ctx).summary()))
            args.counted = True
        if "walk" in stages and args.no_walk:
            print("build: the walk stage is left out (--no-walk)")
        elif "walk" in stages and ran_its_course(ended):
            _warn_without_snapshot(ctx, args)
            args.walked, args.walk_began = True, time.time()
            result = pipeline.explore(ctx, args.serial, args.snapshot, reset=args.reset)
            print(f"explore: {result.moves} moves; {result.stopped}")
            ended = result.stopped
        if not ran_its_course(ended):
            print(f"build: stopped here, because a stage before the modules "
                  f"{_why_not(ended)}")
        if not picked or not ran_its_course(ended):
            return exit_code(ended)
        results = pipeline.build(ctx, picked, tuple(args.journey), args.serial, args.rewalk,
                                 walk=not args.no_walk, snapshot=args.snapshot,
                                 say=print, warn=lambda line: print(line, file=sys.stderr),
                                 reset=args.reset, rejudge=args.rejudge)
    line = _out_of_date(ctx, results)                # only the results that count, from here
    counts = results["scorecard"]["counts"]
    print(f"build: {len(results['journeys'])} journeys have results; accessibility "
          f"scorecard: {counts['fails']} rules with evidence against them, "
          f"{counts.get('to look at', 0)} with something to look at, "
          f"{counts['no problem found']} with no problem found, "
          f"{counts['not checked']} not checked. Saved to {ctx.space.results}")
    if line:
        print(line, file=sys.stderr)
    if results.get(pipeline.GAVE_UP):
        print(f"build: a walk gave up ({results[pipeline.GAVE_UP]}); what it could not "
              "walk is not checked", file=sys.stderr)
        return 1
    return 0


def _out_of_date(ctx: pipeline.Context, results: dict[str, Any]) -> str:
    """Leave out of `results` those of journeys that do not count, work the scorecard out
    again from the rest, and return the lines to end with when some of them were judged on
    an older walk than the one a build would now judge, or on another build of the app
    ("" when none). It goes to stderr,
    which keeps `--json` output clean."""
    builder.mark_judged_on(ctx.space, results, platform=ctx.profile, rules=modules.rules())
    lines = (builder.out_of_date_line(results, ctx.app.id), builder.builds_line(results))
    return "\n".join(line for line in lines if line)


def _scorecard(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    results = builder.read_results(ctx.space)
    line = _out_of_date(ctx, results)
    if not results.get("journeys"):
        raise JourneyError(f"no results yet: `journey build {ctx.app.id}` first")
    card = builder.scorecard(results, modules.rules(),
                             builder.counting(read_book(ctx.space)))
    text = scorecard.markdown(card, f"Accessibility scorecard: {ctx.app.name}")
    if args.save:
        args.save.write_text(text + "\n", encoding="utf-8")
        print(f"scorecard: {args.save}")
    else:
        print(json.dumps(card.to_dict(), indent=2) if args.json else text)
    if line:
        print(line, file=sys.stderr)


LESS_SURE = {
    "flutter": "The app is built with Flutter. The simulated screen reader was compared with "
               "real TalkBack on native Android screens only, so confirm what it says by ear.",
    "react-native": "The app is built with React Native. The simulated screen reader was "
                    "compared with real TalkBack on native Android screens only, so confirm "
                    "what it says by ear.",
}


def _report_file(ctx: pipeline.Context, args: argparse.Namespace) -> Path:
    path: Path = args.save or ctx.space.root / "wcag-2.1-aa.html"
    if path.suffix not in (".html", ".md", ".json"):
        raise JourneyError(f"{path.name}: the report is written as .html, .md or .json")
    if not path.resolve().parent.is_dir() and args.save:
        raise JourneyError(f"{path.parent} is not a folder")
    return path


def _wcag(ctx: pipeline.Context, args: argparse.Namespace, only: Sequence[str] = (),
          ask: bool = False) -> None:
    """`only`: the report is about these journeys alone, and only what was judged on their
    newest walk: what `journey check` just did, with nothing left over from before.
    `ask` (or --merge): the model may be asked which findings are the same problem."""
    path = _report_file(ctx, args)
    results = builder.read_results(ctx.space)
    line = _out_of_date(ctx, results)
    if only:
        results["journeys"] = {
            i: {**entry, "results": {k: r for k, r in entry["results"].items()
                                     if not r.get("out_of_date")}}
            for i, entry in results["journeys"].items() if i in only}
        line = builder.builds_line(results)
    if not results.get("journeys"):
        raise JourneyError(f"no results yet: `journey build {ctx.app.id}` first")
    # a check that ran on all of `only` ran on all there is to report on
    card = builder.scorecard(results, modules.rules(),
                             set(only) or builder.counting(read_book(ctx.space)))
    ran = set(card.checks_run) - set(card.partly)
    builds = sorted({r["build"] for e in results["journeys"].values()
                     for r in e.get("results", {}).values() if r.get("build")})
    ios = ctx.platform is Platform.IOS
    known, tried = len(checkup.eligible(read_book(ctx.space))), len(results["journeys"])
    limits = [x for x in (
        f"{tried} of the {known} known tasks that need no account were finished and checked. "
        "Problems in the others are not in this report." if tried < known else "",
        LESS_SURE.get(ctx.app.framework, ""),
        "What a screen reader says is worked out from what the app tells the phone. It was "
        "not heard from " + ("VoiceOver." if ios else "TalkBack."),
        "Tasks that need an account were not tried.", line) if x]
    found, repeats = pipeline.merge_repeats(ctx, builder.problems(results), modules.rules(),
                                            ask or getattr(args, "merge", False))
    report = wcag21.Report(
        ctx.app.name, "iPhone" if ios else "Android", ", ".join(builds),
        f"{datetime.now():%Y-%m-%d}", len(results["journeys"]),
        wcag21.lay_out(found, modules.rules(), ran, card.partly),
        tuple(limits), merged=not repeats)
    if path.suffix == ".html":
        text = wcag21.html(wcag21.with_pictures(report, builder.pictures(ctx.space,
                                                                         ctx.profile)))
    else:
        text = (wcag21.markdown(report) if path.suffix == ".md"
                else json.dumps(report.to_dict(), indent=2) + "\n")
    path.write_text(text, encoding="utf-8")
    print(", ".join(f"{status}: {n}" for status, n in report.counts.items()))
    print(f"report: {path}" + ("  (it holds screenshots: look before you share it)"
                               if path.suffix == ".html" else ""))
    if repeats:
        print(f"{repeats}: `journey wcag {ctx.app.id} --platform {ctx.platform.value} "
              "--merge` puts repeats together (one question to the model)", file=sys.stderr)
    if line:
        print(line, file=sys.stderr)


def _check_parser(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    check = sub.add_parser("check", help="from an app to its WCAG 2.1 AA report, in one go: "
                                         "find its main tasks, walk them, check the screens")
    check.add_argument("app", help="an app journey knows (`journey apps`), or its build: an "
                       ".apk/.apks/.xapk/.apkm file, or an iOS .app built for the simulator; "
                       "with --from, the app's package")
    check.add_argument("--from", dest="store", default="",
                       help="get the build from f-droid, apk-pure or google-play (Android)")
    check.add_argument("--platform", choices=[p.value for p in Platform], default=None,
                       help="only needed for an app journey knows on both")
    check.add_argument("--tasks", type=int, default=checkup.TASKS, metavar="N",
                       help=f"check the N most important tasks (default {checkup.TASKS})")
    check.add_argument("--save", type=Path, default=None, metavar="FILE",
                       help="where to write the report: .html, .md or .json "
                            "(default: wcag-2.1-aa.html in the app's folder)")
    go = check.add_mutually_exclusive_group()
    go.add_argument("--plan", action="store_true",
                    help="only say what it would do and cost: no phone, no model")
    go.add_argument("--yes", action="store_true", help="start without asking")
    check.add_argument("--rewalk", action="store_true",
                       help="walk every one of the tasks again, not only the new ones")
    check.add_argument("--serial", default="",
                       help="which emulator or simulator (default: the only one)")
    check.add_argument("--snapshot", default="",
                       help="emulator snapshot to start from (default: the app's own in "
                            "apps.toml, else JOURNEY_SNAPSHOT)")
    _reset_flag(check)


def _check(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    """From an app to its report. Everything that can be refused is refused before the
    person is asked, and nothing that costs starts before they say yes."""
    if args.tasks < 1:
        raise JourneyError("--tasks takes a number from 1 up")
    app, platform, build = builds.find(
        workspace, args.app, store=args.store,
        platform=Platform(args.platform) if args.platform else None)
    if build is not None and builds.iphone_only(build):
        raise JourneyError("this build runs on a real iPhone only, and walks need a simulator. "
                           "Give a .app that Xcode built for the simulator")
    args.app, args.platform = app.id, platform.value         # what the record of use reads
    ctx = pipeline.Context(settings, workspace, app, platform)
    _report_file(ctx, args)
    version = build.version if build is not None else ""
    todo = _planned(ctx, args, version)
    print("\n".join(checkup.lines(todo, app.name)))
    if args.plan:
        return 0
    if not todo.idle and not args.yes and not _agreed():
        print("nothing was started")
        return 0
    return _checked(ctx, args, todo, version)


def _planned(ctx: pipeline.Context, args: argparse.Namespace, version: str) -> checkup.Plan:
    """`version`: of the build handed over now. A task walked on another one is walked
    again, so the report is about the build the person gave."""
    book = read_book(ctx.space)
    phase, how = (str((book or {}).get(k) or "") for k in ("phase", "phase_detail"))
    # the list says itself how the search for tasks ended; a walk comes only after one
    searched = ran_its_course(how) if phase == "research done" else phase.startswith("explore")

    def again(journey: dict[str, Any]) -> bool:
        walked = builder.build_of_run(ctx.space, LIGHT, str(journey.get("run_id") or ""))
        return args.rewalk or bool(version and walked != version)

    return checkup.plan(book, ctx.platform.value, args.tasks, searched=searched,
                        again=again,
                        current=builder.up_to_date(ctx.space, book or {}, modules.picks(),
                                                   ctx.profile))


def _agreed() -> bool:
    if not sys.stdin.isatty():
        raise JourneyError("nobody is here to say yes: add --yes to start, or --plan to only "
                           "see the plan")
    try:
        return input("Start? [y/N] ").strip().lower() in YES
    except EOFError:
        return False


REPORT = ("report", "WCAG report")
CARRY_ON = "Run the same command again to carry on from here"


def _checked(ctx: pipeline.Context, args: argparse.Namespace, todo: checkup.Plan,
             version: str) -> int:
    walks = todo.research or bool(todo.walk)
    if walks:                                # before research, which costs
        pipeline.check_phone(ctx, args.serial, args.snapshot)
    steps = [*([pipeline.RESEARCH] if todo.research else []),
             *([pipeline.EXPLORE, pipeline.WRAP] if walks else []), pipeline.JUDGE, REPORT]
    with running(ctx.space, "check", "Check of the app", steps) as activity:
        if todo.research:
            ended = _researched(ctx)
            if not ran_its_course(ended):
                return _cut_short("the search for tasks", ended)
            todo = _planned(ctx, args, version)
        if not todo.tasks:
            raise JourneyError(
                "no task was found in public pages that can be tried signed out. "
                f"`journey explore {ctx.app.id} --platform {ctx.platform.value}` looks for "
                "them inside the app; then run this again")
        if todo.walk:
            _warn_without_snapshot(ctx, args)
            args.walked, args.walk_began = True, time.time()
            walked = pipeline.explore(ctx, args.serial, args.snapshot, reset=args.reset,
                                      journey_ids=todo.walk)
            print(f"walk: {walked.moves} moves; {walked.stopped}")
            if not ran_its_course(walked.stopped):
                return _cut_short("the walk", walked.stopped)
        statuses = {j["id"]: j.get("status") for j in (read_book(ctx.space) or {})["journeys"]}
        done = [i for i in todo.tasks if statuses.get(i) == "completed"]
        print(f"tasks: {len(done)} of {len(todo.tasks)} were finished")
        if not done:
            print("no task was finished, so there is nothing to check and no report. "
                  f"`journey status {ctx.app.id} --platform {ctx.platform.value}` says why",
                  file=sys.stderr)
            return 1
        # the walks are made: nothing here needs the phone
        pipeline.build(ctx, modules.picks(), done, walk=False, say=print)
        if ctx.stop_asked_since(ctx.began):
            return _cut_short("the check of the screens", pipeline.STOPPED_BY_PERSON)
        activity.step(*REPORT)
        _wcag(ctx, args, done, ask=not todo.idle)
    return 0


def _cut_short(stage: str, ended: str) -> int:
    """No report is written of half a check."""
    print(f"check: {stage} {_why_not(ended)} ({ended}), so no report was written. {CARRY_ON}",
          file=sys.stderr)
    return exit_code(ended)


def _use(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    module = modules.find(args.module)
    if not args.png.is_file():
        raise JourneyError(f"{args.png} is not a file")
    options = {k: v for k, v in (("want", args.want), ("language", args.language)) if v}
    shot = Shot(png=args.png.read_bytes(),
                screen=builder.load_screen(args.tree) if args.tree else None,
                name=args.png.stem, options=options)
    tools = Tools(pipeline.make_llm(settings, settings.access_effort)
                  if module.uses_model or args.want else None)
    result = builder.judge_shot(module, tools, shot)
    print(json.dumps(result.to_dict(), indent=2) if args.json else
          "\n".join(result_lines(module.label, result)))
    return 0


def result_lines(label: str, result: Result) -> list[str]:
    """One module's result, for the terminal."""
    out = [f"{label}: {result.verdict}: {result.summary}"]
    out += [f"  {f.severity}: {f.kind}: {f.where}: {f.detail}" for f in result.findings]
    out += [f"  {key}: {value}" for key, value in result.facts.items()
            if not isinstance(value, list | dict)]
    return out


def _score(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    book = read_book(ctx.space)
    if book is None:
        raise JourneyError(f"no journeys yet for {ctx.app.id}: run research first")
    path = ctx.space.answer_key
    if args.init:
        listed, added = score.init_key(path, book)
        print(f"answer key: {path} ({listed} journeys, {added} new); fill in every null")
        return
    if args.fill:
        score.init_key(path, book)               # every journey is in the key, new ones too
        _fill(ctx, path, book)
    key = score.read_key(path)
    if key is None:
        raise JourneyError(f"no answer key yet: `journey score {ctx.app.id} --fill` asks "
                           f"one question at a time (or --init, then edit {path})")
    events = read_events(ctx.space, limit=1_000_000)
    result = score.score(key, book, score.second_looks(events))
    print(json.dumps(result.to_dict(), indent=2) if args.json else
          "\n".join(score.lines(result)))


YES, NO, SKIP, QUIT = ("y", "yes"), ("n", "no"), ("s", "skip", ""), ("q", "quit")


def _fill(ctx: pipeline.Context, path: Path, book: dict[str, Any],
          ask: Callable[[str], str] | None = None) -> None:
    """Ask a person the open questions of the answer key, one at a time. Each answer is
    saved at once; skipping or quitting leaves the rest open. Nothing is ever answered
    for them."""
    ask = ask or input
    key = score.read_key(path) or {}
    todo = score.questions(key, book)
    journeys = {j["id"]: j for j in book.get("journeys", [])}
    print(f"{len(todo)} answers are open. y = yes, n = no, Enter = skip, q = stop here. "
          f"The screenshots of each journey are on its page: run `journey serve`.")
    shown_for = ""
    try:
        for number, question in enumerate(todo, 1):
            j = journeys.get(question.journey_id, {})
            if question.journey_id != shown_for:
                shown_for = question.journey_id
                print(f"\n{question.name}")
                # not what the second look said: the answer is what it is graded by
                for label, value in (("goal", j.get("goal")), ("ended", j.get("status")),
                                     ("the walk said", j.get("outcome"))):
                    if value:
                        print(f"  {label}: {value}")
                print(f"  page: http://127.0.0.1:8787/#journey/{question.journey_id}")
            reply = ask(f"  [{number}/{len(todo)}] {question.ask} [y/n/Enter/q] ").strip().lower()
            if reply in QUIT:
                break
            if reply in YES or reply in NO:
                score.answer(path, question, reply in YES)
        else:
            print("\nA real journey that is not on the list at all? Name it, or press Enter.")
            while name := ask("  missed: ").strip():
                if name.lower() in (*NO, *QUIT, *SKIP):
                    break                    # an answer to the question, not a journey's name
                if name.lower() in YES:
                    print("  Type its name, or press Enter.")
                    continue
                score.add_missed(path, name)
    except EOFError:
        print()
    left = len(score.questions(score.read_key(path) or {}, book))
    print(f"{len(todo) - left} answered, {left} still open. Saved to {path}\n")


def _reflect(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    found = pipeline.lessons(ctx)
    new = len(found.lessons) - len(found.again)
    print(f"{new} new lessons filed, {len(found.again)} already on file; "
          "`journey lessons` lists them")
    for lesson in found.lessons:
        print(f"  {lesson.id}: {lesson.title} ({lesson.reach})")
    if found.left_out:
        print(f"{len(found.left_out)} suggestions were left out: a lesson must help on any "
              "app, not only this one")
        for why in found.left_out:
            print(f"  {why}")


def _stop(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    if not live(ctx.space.activity, read_activity(ctx.space.activity)):
        # a request left lying would stop the next command the moment it began
        print(f"nothing is running for {ctx.app.id} in {ctx.workspace.home}: there is "
              "nothing to stop (another workspace? set JOURNEY_HOME)")
        return
    ctx.space.root.mkdir(parents=True, exist_ok=True)
    (ctx.space.root / "stop").write_text("stop\n", encoding="utf-8")
    print("asked the running stage to stop; it ends after its current step")


DECISIONS = {"accept": Decision.ACCEPTED, "reject": Decision.REJECTED, "done": Decision.DONE}


def _lessons(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    book = LessonBook(workspace.lessons)
    if args.decision:
        return _decide(book, args)
    lessons = book.all()
    if not lessons:
        print("no lessons yet: `journey reflect APP` after a run")
        return 0
    for lesson in sorted(lessons, key=lambda x: (x.decision != Decision.PROPOSED, x.id)):
        runs = len(lesson.seen_in)
        print(f"[{lesson.decision.value}] {lesson.id}  ({lesson.area.value}, "
              f"{lesson.confidence} confidence, {runs} run{'s' if runs != 1 else ''}, "
              f"{lesson.reach})")
        print(f"    {lesson.title}")
        print(f"    problem:  {lesson.problem}")
        print(f"    proposal: {lesson.proposal}")
        print(f"    test:     {lesson.test}")
        if lesson.beyond:
            print(f"    beyond this app: {lesson.beyond}")
        for sign in lesson.signals:
            print(f"    fact:     {sign['fact']}")
    return 0


def _decide(book: LessonBook, args: argparse.Namespace) -> int:
    if not args.lesson:
        raise JourneyError("which lesson? give its id (see `journey lessons`)")
    at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    lesson = book.decide(args.lesson, DECISIONS[args.decision], args.note, at)
    if lesson is None:
        raise JourneyError(f"no lesson with the id {args.lesson!r}")
    print(f"{lesson.id}: {lesson.decision.value}")
    if lesson.decision is Decision.ACCEPTED:
        print("Nothing was changed. An accepted lesson is carried out by a developer, "
              "with a test; mark it `done` afterwards.")
    return 0


# ---- what journey records of its own use (journey.telemetry) -------------------------
DURATIONS = ((1, "<1s"), (10, "1-10s"), (60, "10-60s"), (600, "1-10min"), (3600, "10-60min"))


def duration_bucket(seconds: float) -> str:
    return next((label for limit, label in DURATIONS if seconds < limit), ">1h")


def consent(settings: Settings) -> telemetry.Consent:
    return telemetry.Consent(settings.telemetry, settings.otel_endpoint, settings.otel_headers)


def journey_frames(err: BaseException) -> tuple[str, ...]:
    """Where in journey an error was raised: file and function, journey's own frames only
    (no line text, no other library, no path outside the package)."""
    package = Path(__file__).resolve().parent
    frames = []
    for frame in traceback.extract_tb(err.__traceback__):
        where = Path(frame.filename).resolve()
        if where.is_relative_to(package):
            inside = where.relative_to(package.parent).as_posix()
            frames.append(f"{inside}:{frame.name}")
    return tuple(frames[-8:])


def _record_use(args: argparse.Namespace, argv: Sequence[str], code: int, seconds: float,
                failure: BaseException | None) -> None:
    """Keep a `command` event (and an `error`, a walk's `run_summary`, a `score`), as far
    as the person's telemetry level allows. Whatever goes wrong here, the command's own
    result stands."""
    try:
        settings = load_settings()
    except JourneyError:
        return
    agreed = consent(settings)
    if not agreed.records:
        return
    workspace = Workspace(settings.home)
    events: list[telemetry.Event] = [telemetry.Command(
        args.command, telemetry.redact.flag_names(argv), code, duration_bucket(seconds),
        "{}.{}".format(*sys.version_info[:2]), sys.platform)]
    try:
        if failure is not None:
            events.append(telemetry.Error(args.command, type(failure).__name__,
                                          journey_frames(failure)))
        if code != 2 and (getattr(args, "walked", False) or getattr(args, "counted", False)):
            events += _run_events(settings, workspace, args)
    except Exception as err:                 # a damaged record: the command still counts
        logging.getLogger(__name__).debug("telemetry: %s", err)
    for event in events:
        telemetry.record(workspace, agreed, event, __version__)


def _run_events(settings: Settings, workspace: Workspace,
                args: argparse.Namespace) -> list[telemetry.Event]:
    app = find_app(args.app, workspace.catalog)
    ctx = pipeline.Context(settings, workspace, app, Platform(args.platform))
    label = telemetry.redact.app_label(app.id, not app.own, telemetry.local.salt(workspace))
    found: list[telemetry.Event | None] = [
        pipeline.reader_gap(ctx) if getattr(args, "counted", False) else None]
    if getattr(args, "walked", False):
        found += [pipeline.run_summary(ctx, args.command, label,
                                       getattr(args, "walk_began", None)),
                  pipeline.score_summary(ctx, label)]
    return [event for event in found if event is not None]


def _usage(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    totals = telemetry.local.usage(telemetry.local.read(workspace))
    print(f"telemetry: {settings.telemetry} (see `journey share`); "
          f"{totals['events']} events recorded in {workspace.telemetry}"
          + (f" since {totals['since']}" if totals["since"] else ""))
    for name, count in totals["commands"].items():
        failed = totals["failed"].get(name, 0)
        print(f"  {name:12} {count:5}" + (f"  ({failed} did not succeed)" if failed else ""))
    for kind, count in totals["errors"].items():
        print(f"  error {kind}: {count}")
    walks = totals["walks"]
    if walks["runs"]:
        print(f"  walks: {walks['runs']}, {walks['moves']} moves, "
              f"${walks['cost_usd']:.2f}, {walks['seconds'] / 3600:.1f} h")
    return 0


def _share(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    agreed = consent(settings)
    if not args.preview:
        where = otel_host(settings.otel_endpoint) or "nowhere (JOURNEY_OTEL_ENDPOINT is not set)"
        print(f"level: {settings.telemetry} (one of {', '.join(TELEMETRY_LEVELS)}; "
              f"JOURNEY_TELEMETRY sets it)\nsent to: "
              f"{where if agreed.sends else 'nothing is sent'}\n"
              "`journey share --preview` prints exactly what would be sent; "
              "docs/TELEMETRY.md says what each level holds.")
        return 0
    level = int(args.level or agreed.number or 1)
    events = telemetry.local.read(workspace)
    sent = telemetry.preview(events, level, __version__, last=max(1, args.last))
    print(json.dumps([{"path": path, "body": body} for path, body in sent], indent=2))
    if not sent:
        print(f"(nothing recorded at level {level} yet)", file=sys.stderr)
    elif not agreed.sends:
        print(f"(not sent: your level is {settings.telemetry!r}"
              + ("" if settings.otel_endpoint else " and JOURNEY_OTEL_ENDPOINT is not set")
              + ")", file=sys.stderr)
    return 0


def otel_host(endpoint: str) -> str:
    return telemetry.otel.host_of(endpoint) if endpoint else ""


def _bench(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    """Read only and offline: nothing is walked, cloned or asked of a model."""
    found = pipeline.benchmark(workspace)
    body = telemetry.redact.body("benchmark", {"sources": found.sources,
                                               "scores": found.scores})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"schema": "journey.bench/1", "journey": __version__,
                                    **body}, indent=2) + "\n", encoding="utf-8")
    telemetry.record(workspace, consent(settings), found, __version__)
    print(f"bench: {len(found.sources)} source maps, {len(found.scores)} answer keys; "
          f"saved to {args.out}")
    return 0


WORKSPACE_COMMANDS: dict[str, Callable[[Settings, Workspace, argparse.Namespace], int]] = {
    "apps": _apps, "add": _add, "check": _check, "doctor": _doctor, "serve": _serve,
    "lessons": _lessons, "modules": _modules, "use": _use, "snapshot": _snapshot, "usage": _usage,
    "share": _share, "bench": _bench}
APP_COMMANDS: dict[str, Callable[[pipeline.Context, argparse.Namespace], int | None]] = {
    "research": _research, "analyze": _analyze, "explore": _explore, "run": _run,
    "status": _status, "watch": _watch, "report": _report, "reflect": _reflect,
    "score": _score, "build": _build, "scorecard": _scorecard, "wcag": _wcag,
    "stop": _stop, "affected": _affected}


def _source_line(s: dict[str, int]) -> str:
    return (f"source: {s['screens']} screens, {s['paths']} paths; in scope "
            f"{s['screens_in_scope']} screens, {s['paths_in_scope']} paths "
            f"({s['screens_sign_in']} screens need sign-in, {s['screens_internal']} internal, "
            f"{s['screens_unlinked']} unlinked, {s.get('screens_safety', 0)} behind a "
            "safety limit"
            + (f", {s['screens_unseen']} screens the referee cannot tell apart"
               if s.get("screens_unseen") else "") + ")")
