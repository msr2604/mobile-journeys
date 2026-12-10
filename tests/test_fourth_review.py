"""Fixes from a fourth review: how a stage ended, the scorecard, the answer key, flags,
telemetry, lessons and coverage."""

import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from a11y_lens.module import MODEL_FAILED
from journey_core.errors import ConfigError
from journey_core.workspace import Workspace

from journey import builder, cli, pipeline
from journey.activity import DONE, FAILED, how_ended
from journey.coverage import Seen, measure
from journey.lessons import Area, LessonBook
from journey.lessons.lesson import Lesson, lesson_id
from journey.score import init_key, read_key, shown_of
from journey.scorecard import Evidence
from journey.scorecard import build as lay_out
from journey.scorecard.card import CLEAR, UNCHECKED
from journey.source import Scope, SourceMap, SourcePath, SourceScreen
from journey.telemetry import local, otel
from journey.telemetry.redact import scrub
from test_fresh_start import context, model, phone, set_up

# --- how a stage ended ---------------------------------------------------------------


def test_a_quiet_finish_of_research_is_done_and_a_failure_is_failed() -> None:
    assert how_ended("no new journey in 2 rounds in a row (40 s; rule: 2 rounds and 30 s)"
                     "; about 12 journeys in all") == DONE
    assert how_ended("no answer from the model in 2 rounds in a row") == FAILED
    assert how_ended("the model or the phone failed 3 times in a row") == FAILED
    assert how_ended("failed: the phone could not be put back") == FAILED


# --- the scorecard ---------------------------------------------------------------------

RULES = {"reader": {"unlabeled": ("4.1.2",)}}


def result(verdict: str = "no problem found", findings: tuple[dict[str, Any], ...] = (),
           **facts: Any) -> dict[str, Any]:
    return {"module": "reader", "verdict": verdict, "findings": list(findings),
            "facts": facts}


def row(results: dict[str, Any], rule: str = "4.1.2") -> Any:
    card = builder.scorecard(results, RULES)
    return next(r for r in card.rows if r.id == rule)


def test_no_problem_found_needs_every_journey_judged_in_full() -> None:
    both = {"journeys": {"a": {"name": "A", "results": {"reader": result()}},
                         "b": {"name": "B", "results": {"reader": result()}}}}
    assert row(both).status == CLEAR
    one = {"journeys": {"a": {"name": "A", "results": {"reader": result()}},
                        "b": {"name": "B", "results": {}}}}
    assert row(one).status == UNCHECKED                     # B was never judged
    failed = {"journeys": {"a": {"name": "A", "results": {"reader": result()}},
                           "b": {"name": "B", "results": {
                               "reader": result(**{MODEL_FAILED: 2})}}}}
    assert row(failed).status == UNCHECKED                  # the model failed on B
    unknown = {"journeys": {"a": {"name": "A", "results": {"reader": result()}},
                            "b": {"name": "B", "results": {
                                "reader": result("not checked")}}}}
    assert row(unknown).status == UNCHECKED


def test_the_same_finding_on_two_screens_is_two_findings() -> None:
    evidence = [Evidence("unlabeled", "reader", "A", "Home", "a button"),
                Evidence("unlabeled", "reader", "A", "Search", "a button")]
    card = lay_out(evidence, RULES, {"reader"})
    assert next(r for r in card.rows if r.id == "4.1.2").findings == 2


# --- the answer key --------------------------------------------------------------------


def test_a_hand_filled_shown_answer_is_about_the_last_walk(tmp_path: Path) -> None:
    path = tmp_path / "answer_key.json"
    book = {"journeys": [{"id": "s", "name": "s", "status": "completed", "run_id": "run-7"}]}
    init_key(path, book)
    key = read_key(path)
    assert key is not None
    key["journeys"]["s"]["shown"] = True                     # a person fills it in by hand
    path.write_text(json.dumps(key), encoding="utf-8")
    entry = read_key(path)["journeys"]["s"]                  # type: ignore[index]
    assert shown_of(entry, "run-7") is True
    # walked again: the hand answer is about run-7, and is not taken for run-8
    init_key(path, {"journeys": [{**book["journeys"][0], "run_id": "run-8"}]})
    entry = read_key(path)["journeys"]["s"]                  # type: ignore[index]
    assert shown_of(entry, "run-8") is None


# --- stop and build flags --------------------------------------------------------------


def test_explore_hands_its_model_to_the_lessons(tmp_path: Path,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    ctx, device = context(tmp_path), phone()
    set_up(device)
    llm = model(device, {})
    given: list[Any] = []
    monkeypatch.setattr(pipeline, "lessons", lambda c, run, m=None: given.append(m))
    pipeline.explore(ctx, rewalk=True, llm=llm, device=device)
    assert given == [llm]


def test_a_stop_asked_in_an_earlier_stage_of_the_command_stops_the_build(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = context(tmp_path, "completed")
    stop = ctx.space.root / "stop"
    stop.write_text("", encoding="utf-8")
    os.utime(stop, (ctx.began + 1, ctx.began + 1))           # asked after the command began
    asked: list[bool] = []

    def build(*args: Any) -> dict[str, Any]:
        asked.append(args[-1]())                             # should_stop
        return {"journeys": {}, "scorecard": {"counts": {}}}

    monkeypatch.setattr(builder, "build", build)
    monkeypatch.setattr(time, "time", lambda: ctx.began + 5)
    pipeline.build(ctx, [], walk=False)
    assert asked == [True]


def test_no_walk_leaves_out_the_walk_stage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))

    def never(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("the phone is not walked with --no-walk")

    monkeypatch.setattr(pipeline, "explore", never)
    assert cli.main(["build", "wikipedia", "--with", "walk", "--no-walk"]) == 0
    assert "--no-walk" in capsys.readouterr().out


# --- telemetry -------------------------------------------------------------------------


def test_a_local_collector_is_reached_without_the_system_proxy(
        monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[tuple[Any, ...]] = []

    class Opener:
        def open(self, *args: Any, **kwargs: Any) -> Any:
            raise OSError("not sent in a test")

    def build_opener(*handlers: Any) -> Opener:
        built.append(handlers)
        return Opener()

    monkeypatch.setattr(urllib.request, "build_opener", build_opener)
    for url in ("http://localhost:4318/v1/logs", "https://otlp.example.com/v1/logs"):
        with pytest.raises(OSError, match="not sent in a test"):
            otel._post(url, b"{}", {}, 1.0)
    local_proxies = [h for h in built[0] if isinstance(h, urllib.request.ProxyHandler)]
    remote_proxies = [h for h in built[1] if isinstance(h, urllib.request.ProxyHandler)]
    assert len(local_proxies) == 1
    assert local_proxies[0].proxies == {}
    assert remote_proxies == []                    # a remote one may need the proxy


def test_a_send_is_cut_off_at_its_time_however_slowly_the_reply_comes(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(otel, "_warned", [])

    def drip(*args: Any) -> int:
        time.sleep(2)
        return 200

    began = time.monotonic()
    assert not otel.send("https://otlp.example.com", "", [("v1/logs", {})], drip,
                         timeout=0.2)
    assert time.monotonic() - began < 1


def test_the_telemetry_folder_is_never_committed(tmp_path: Path) -> None:
    space = Workspace(tmp_path / "workspace")
    space.home.mkdir(parents=True)                           # made by hand, before journey
    local.install_id(space)
    assert (space.install.parent / ".gitignore").read_text(encoding="utf-8") == "*\n"


def test_home_folders_with_spaces_and_short_tokens_are_scrubbed() -> None:
    assert scrub("/Users/Jane Doe/projects/x") == "~/projects/x"
    assert "Doe" not in scrub("C:\\Users\\Jane Doe\\x")
    assert scrub("ghp_ab12cd34") == "[token]"
    assert scrub("key a1b2c3d4e5f6a7b8c9") == "key [token]"
    assert scrub("claude-sonnet-4-5-20250929") == "claude-sonnet-4-5-20250929"
    assert scrub("screen_read_median_s") == "screen_read_median_s"


def test_the_events_file_stays_small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local, "MAX_BYTES", 2_000)
    space = Workspace(tmp_path)
    for n in range(100):
        local.append(space, {"kind": "command", "n": n, "body": {"command": "status"}})
    assert space.telemetry.stat().st_size <= 2_100
    kept = local.read(space)
    assert kept[-1]["n"] == 99                               # the newest is kept


# --- lessons ---------------------------------------------------------------------------


def lesson(app: str, proposal: str) -> Lesson:
    return Lesson(id=lesson_id(Area.EXPLORER, "unverified_claims"), area=Area.EXPLORER,
                  title="t", problem="p", proposal=proposal, test="t", confidence="low",
                  signals=({"id": "unverified_claims", "count": 1},),
                  seen_in=({"app": app, "platform": "android", "run_id": f"{app}-1"},))


def test_another_apps_different_proposal_is_its_own_lesson(tmp_path: Path) -> None:
    book = LessonBook(tmp_path / "lessons.json")
    book.file(lesson("wikipedia", "check claims twice"))
    book.file(lesson("firefox", "ask for a screenshot of the result"))
    lessons = book.all()
    assert len(lessons) == 2
    assert [x.proposal for x in lessons] == ["check claims twice",
                                             "ask for a screenshot of the result"]
    assert all(len(x.apps) == 1 for x in lessons)
    # the same app with new words still updates its own open lesson
    book.file(lesson("wikipedia", "check every claim twice"))
    assert len(book.all()) == 2
    # and another app asking for the same change joins it
    book.file(lesson("firefox", "check every claim twice"))
    assert book.all()[0].apps == ("firefox", "wikipedia")


def test_a_damaged_lessons_file_is_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "lessons.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"lessons\.json is damaged"):
        LessonBook(path).all()


# --- coverage --------------------------------------------------------------------------


def test_two_screens_seen_only_by_their_words_make_no_path() -> None:
    def screen(name: str) -> SourceScreen:
        return SourceScreen(name, "destination", f"{name}.kt", 1, Scope.IN)

    source = SourceMap(app="demo", platform="android", root="", commit="", start="Main",
                       screens=[screen("Main"), screen("Feed"), screen("Profile")],
                       paths=[SourcePath("Main", "Feed"), SourcePath("Feed", "Profile")])
    got = measure(source, [Seen(("Main",), True, ("Feed", "Profile"))])
    assert got.covered_paths == ["Main -> Feed"]             # Main hosts Feed; not Feed -> Profile
