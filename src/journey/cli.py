"""The `journey` command. Thin on purpose: it parses arguments, calls the pipeline, prints."""

import argparse
import json
import logging
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from journey import __version__, pipeline, score
from journey.book import read_book, read_events
from journey.catalog import Platform, all_apps, find_app
from journey.config import Settings, load_settings
from journey.doctor import run_checks
from journey.errors import JourneyError
from journey.lessons import Decision, LessonBook
from journey.live import app_state
from journey.live.server import serve
from journey.live.terminal import render, watch
from journey.workspace import Workspace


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
    for p in (explore, app_command("run", "all three stages, then the report")):
        p.add_argument("--serial", default="", help="emulator serial (default: the only one)")
        p.add_argument("--snapshot", default="",
                       help="emulator snapshot to start from (makes local changes undoable)")
        p.add_argument("--rewalk", action="store_true",
                       help="walk every journey again, not only the new ones")
        if p is not explore:
            p.add_argument("--source", type=Path, default=None)
    app_command("status", "print the journey list once")
    app_command("watch", "show the journey list live in the terminal")
    app_command("report", "rebuild coverage and the report of the latest run")
    app_command("stop", "ask the running stage to stop cleanly")
    app_command("reflect", "suggest changes to journey itself from the latest run's records")
    scoring = app_command("score", "how right journey was, against an answer key a person "
                                   "wrote (answer_key.json)")
    scoring.add_argument("--init", action="store_true",
                         help="write or extend the answer key for a person to fill in")
    scoring.add_argument("--json", action="store_true", help="print the score as JSON")
    review = sub.add_parser("lessons", help="list the suggested changes to journey, or decide "
                                            "on one (nothing is applied automatically)")
    review.add_argument("decision", nargs="?", choices=["accept", "reject", "done"],
                        help="omit to list the lessons")
    review.add_argument("lesson", nargs="?", help="the lesson's id")
    review.add_argument("--note", default="", help="why")
    dash = sub.add_parser("serve", help="the live dashboard (local web page)")
    dash.add_argument("--port", type=int, default=8787)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    try:
        return _dispatch(args)
    except JourneyError as err:
        print(f"journey: {err}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("journey: interrupted", file=sys.stderr)
        return 130


def _dispatch(args: argparse.Namespace) -> int:
    settings = load_settings()
    workspace = Workspace(settings.home)
    if args.command in WORKSPACE_COMMANDS:
        return WORKSPACE_COMMANDS[args.command](settings, workspace, args)
    app = find_app(args.app, workspace.catalog)
    ctx = pipeline.Context(settings, workspace, app, Platform(args.platform))
    APP_COMMANDS[args.command](ctx, args)
    return 0


# ---- commands about the whole workspace --------------------------------------------
def _apps(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    for app in all_apps(workspace.catalog):
        mine = "  (yours)" if app.own else ""
        print(f"{app.id:16} {app.name:16} {app.framework:22} account: {app.account}{mine}")
    if not workspace.catalog.exists():
        print(f"\nadd your own apps in {workspace.catalog} (see the README)")
    return 0


def _doctor(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    checks = run_checks(settings)
    for check in checks:
        print(f"{'ok ' if check.ok else 'FIX'}  {check.name}: {check.detail}")
    return 0 if all(c.ok for c in checks) else 1


def _serve(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    serve(workspace, args.port)
    return 0


# ---- commands about one app ----------------------------------------------------------
def _research(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    done = pipeline.research(ctx)
    print(f"research: {done.journeys} journeys after {done.rounds} rounds "
          f"({done.probes} probes); {done.stopped}")


def _analyze(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    source = pipeline.analyze_source(ctx, args.source, args.version_tag)
    print(_source_line(source.summary()))
    for note in source.notes:
        print(f"  note: {note}")


def _explore(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    result = pipeline.explore(ctx, args.serial, args.snapshot, args.rewalk)
    print(f"explore: {result.moves} moves; {result.stopped}")


def _run(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    """All three stages, one after the other."""
    done = pipeline.research(ctx)
    print(f"research: {done.journeys} journeys; {done.stopped}")
    if args.source is None and not ctx.app.repo(ctx.platform):
        print("source: skipped (no repository for this app, so no coverage numbers)")
    else:
        print(_source_line(pipeline.analyze_source(ctx, args.source).summary()))
    _explore(ctx, args)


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


def _score(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    book = read_book(ctx.space)
    if book is None:
        raise JourneyError(f"no journeys yet for {ctx.app.id}: run research first")
    path = ctx.space.answer_key
    if args.init:
        listed, added = score.init_key(path, book)
        print(f"answer key: {path} ({listed} journeys, {added} new); fill in every null")
        return
    key = score.read_key(path)
    if key is None:
        raise JourneyError(f"no answer key yet: `journey score {ctx.app.id} --init`, then "
                           f"fill in {path}")
    events = read_events(ctx.space, limit=1_000_000)
    result = score.score(key, book, score.second_looks(events))
    print(json.dumps(result.to_dict(), indent=2) if args.json else
          "\n".join(score.lines(result)))


def _reflect(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    found = pipeline.lessons(ctx)
    print(f"{len(found)} lessons filed; `journey lessons` lists them")
    for lesson in found:
        print(f"  {lesson.id}: {lesson.title}")


def _stop(ctx: pipeline.Context, args: argparse.Namespace) -> None:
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
              f"{lesson.confidence} confidence, seen in {runs} run{'s' if runs != 1 else ''})")
        print(f"    {lesson.title}")
        print(f"    problem:  {lesson.problem}")
        print(f"    proposal: {lesson.proposal}")
        print(f"    test:     {lesson.test}")
        for signal in lesson.signals:
            print(f"    fact:     {signal['fact']}")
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


WORKSPACE_COMMANDS: dict[str, Callable[[Settings, Workspace, argparse.Namespace], int]] = {
    "apps": _apps, "doctor": _doctor, "serve": _serve, "lessons": _lessons}
APP_COMMANDS: dict[str, Callable[[pipeline.Context, argparse.Namespace], None]] = {
    "research": _research, "analyze": _analyze, "explore": _explore, "run": _run,
    "status": _status, "watch": _watch, "report": _report, "reflect": _reflect,
    "score": _score,
    "stop": _stop}


def _source_line(s: dict[str, int]) -> str:
    return (f"source: {s['screens']} screens, {s['paths']} paths; in scope "
            f"{s['screens_in_scope']} screens, {s['paths_in_scope']} paths "
            f"({s['screens_sign_in']} screens need sign-in, {s['screens_internal']} internal, "
            f"{s['screens_unlinked']} unlinked, {s.get('screens_safety', 0)} behind a "
            "safety limit)")
