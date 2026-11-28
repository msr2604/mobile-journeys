"""The `journey` command. Thin on purpose: it parses arguments, calls the pipeline, prints."""

import argparse
import json
import logging
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from journey import __version__, access, pipeline, score, scorecard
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
    _accessibility_commands(sub, app_command)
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


def _accessibility_commands(sub: Any, app_command: Callable[[str, str],
                                                            argparse.ArgumentParser]) -> None:
    """The commands of the accessibility checks (journey.access)."""
    checks = app_command("access", "accessibility checks on the journeys of the latest run, "
                                   "from the screens it saved (no phone needed)")
    checks.add_argument("--journey", default="", help="check only this journey (its id)")
    checks.add_argument("--only", action="append", choices=list(access.SAVED), default=[],
                        help="run only this check (may be given more than once)")
    checks.add_argument("--run", default="", help="a run's id (default: the latest run)")
    live = app_command("access-walk", "walk journeys again on the phone under one "
                                      "accessibility condition")
    live.add_argument("mode", choices=list(pipeline.LIVE_WALKS),
                      help="blind: by ear only; large-text, dark, high-contrast: with the "
                           "phone set that way; motion: watch each screen for movement")
    live.add_argument("--journey", action="append", default=[],
                      help="a journey's id (may be given more than once; default: every "
                           "completed journey)")
    live.add_argument("--serial", default="", help="emulator serial (default: the only one)")
    card = app_command("scorecard", "the accessibility findings laid against the WCAG 2.2 rules")
    card.add_argument("--json", action="store_true", help="print it as JSON")
    card.add_argument("--save", type=Path, default=None, help="write it to this file as Markdown")
    one = sub.add_parser("screen", help="accessibility of one screenshot: colour and "
                                        "contrast; with --tree also the screen reader, the "
                                        "fit and the words")
    one.add_argument("png", type=Path, help="the screenshot")
    one.add_argument("--tree", type=Path, default=None,
                     help="the screen's elements as a walk saved them (shots/0001.json)")
    one.add_argument("--want", default="", help="something to find on the screen by ear")
    one.add_argument("--large-text", action="store_true",
                     help="the screenshot was taken with the largest text: check what broke")
    one.add_argument("--json", action="store_true", help="print the result as JSON")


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


def _access(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    run = ctx.space.run(args.run) if args.run else ctx.space.latest_run()
    book = read_book(ctx.space)
    if run is None or book is None or not run.root.is_dir():
        raise JourneyError(f"no run to check: `journey explore {ctx.app.id}` first")
    results = access.check_run(ctx.space, run, book, ctx.llm(ctx.settings.access_effort),
                               journey_id=args.journey, only=tuple(args.only), say=print)
    _card_line(results, ctx.space.access)


def _access_walk(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    results = pipeline.live_walk(ctx, args.mode, tuple(args.journey), args.serial, say=print)
    _card_line(results, ctx.space.access)


def _card_line(results: dict[str, Any], where: Path) -> None:
    counts = results["scorecard"]["counts"]
    print(f"accessibility: {len(results['journeys'])} journeys have results; scorecard: "
          f"{counts['fails']} rules with evidence against them, "
          f"{counts['no problem found']} with no problem found, "
          f"{counts['not checked']} not checked. Saved to {where}")


def _scorecard(ctx: pipeline.Context, args: argparse.Namespace) -> None:
    results = access.read_results(ctx.space)
    if not results.get("journeys"):
        raise JourneyError(f"no accessibility results yet: `journey access {ctx.app.id}` first")
    card = access.scorecard(results)
    text = scorecard.markdown(card, f"Accessibility scorecard: {ctx.app.name}")
    if args.save:
        args.save.write_text(text + "\n", encoding="utf-8")
        print(f"scorecard: {args.save}")
    else:
        print(json.dumps(card.to_dict(), indent=2) if args.json else text)


def _screen(settings: Settings, workspace: Workspace, args: argparse.Namespace) -> int:
    if not args.png.is_file():
        raise JourneyError(f"{args.png} is not a file")
    screen = access.load_screen(args.tree) if args.tree else None
    result = access.check_screen(pipeline.make_llm(settings, settings.access_effort),
                                 args.png.read_bytes(), screen, args.want, args.large_text)
    print(json.dumps(result, indent=2) if args.json else "\n".join(_screen_lines(result)))
    return 0


def _screen_lines(result: dict[str, Any]) -> list[str]:
    colour, reader = result[access.COLOURS], result[access.READER]
    out = [f"colours: {colour['verdict']}: {colour['summary']}"]
    out += [f"  contrast {m['ratio']} to 1 (needs {m['needed']}): \"{m['text']}\" "
            f"{m['text_colour']} on {m['background']}" for m in colour["contrast_failures"]]
    out += [f"  {s['severity']}: {s['where']}: {s['what']} ({', '.join(s['who'])})"
            for s in colour["seen"]]
    out += [f"  note: {n}" for n in colour["notes"]]
    large = result.get(access.LARGE_TEXT)
    if large:
        out.append(f"largest text: {large['verdict']}: {large['summary']}")
        out += [f"  {p['detail']}" for p in large["problems"]]
        out += [f"  {s['severity']}: {s['where']}: {s['what']}" for s in large["seen"]]
    if "note" in reader:
        return [*out, f"screen reader: {reader['note']}"]
    out.append(f"screen reader: {len(reader['stops'])} stops, "
               f"{len(reader['findings'])} problems")
    out += [f"  {f['severity']}: {f['detail']}" for f in reader["findings"]]
    if "find" in reader:
        found = reader["find"]
        out.append(f"  by ear, to get to \"{found['want']}\": "
                   + (f"\"{found['picked']}\"" if found["picked"] else "nothing fits")
                   + (f" ({found['trouble']})" if found["trouble"] else ""))
    out += [f"fit: {p['detail']}" for p in result.get("fit", [])]
    words = result[access.WORDS]
    out.append(f"plain words: {words['verdict']}: {words['summary']}")
    out += [f"  {s['severity']}: \"{s['words']}\": {s['why']} Plainer: \"{s['plainer']}\""
            for s in words["seen"]]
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
    "apps": _apps, "doctor": _doctor, "serve": _serve, "lessons": _lessons,
    "screen": _screen}
APP_COMMANDS: dict[str, Callable[[pipeline.Context, argparse.Namespace], None]] = {
    "research": _research, "analyze": _analyze, "explore": _explore, "run": _run,
    "status": _status, "watch": _watch, "report": _report, "reflect": _reflect,
    "score": _score, "access": _access, "access-walk": _access_walk,
    "scorecard": _scorecard,
    "stop": _stop}


def _source_line(s: dict[str, int]) -> str:
    return (f"source: {s['screens']} screens, {s['paths']} paths; in scope "
            f"{s['screens_in_scope']} screens, {s['paths_in_scope']} paths "
            f"({s['screens_sign_in']} screens need sign-in, {s['screens_internal']} internal, "
            f"{s['screens_unlinked']} unlinked, {s.get('screens_safety', 0)} behind a "
            "safety limit)")
