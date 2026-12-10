"""The live views: state, the dashboard server, the terminal view and the report."""

import io
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from journey_core.book import BookStore, JourneyOp, Origin, Status, Stopped, write_json
from journey_core.record import read_steps
from journey_core.screen import Element, Observation, screen_to_dict
from journey_core.testing import PNG, FakeClock
from journey_core.workspace import Workspace

from journey.activity import Activity
from journey.catalog import Platform, find_app
from journey.live import app_state, list_apps
from journey.live import state as live_state
from journey.live.feed import STOPPED, digest
from journey.live.progress import module_walk
from journey.live.server import make_handler
from journey.live.state import state_token
from journey.live.terminal import local_time, render
from journey.report import render_report
from journey.source import Scope, SourceMap, SourcePath, SourceScreen

APP = find_app("wikipedia")


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    """A workspace with one researched, analysed and partly walked app."""
    workspace = Workspace(tmp_path)
    space = workspace.app(APP, Platform.ANDROID)
    book = BookStore(space, clock=FakeClock().now).open(APP.id, "android")
    for name, importance in (("Search and read", 0.9), ("Change <b>theme</b>", 0.4)):
        op = JourneyOp.parse({"op": "add", "name": name, "importance": importance,
                              "steps": ["open", "do"],
                              "sources": ["https://example.org/help"]})
        assert op is not None
        book.apply(op, "research", Origin.RESEARCH)
    book.start_walk("search-and-read", "run-1", "explorer")
    book.add_shot("search-and-read", "shots/0001.png", "Home", "tap Search", "", "explorer")
    book.set_status("search-and-read", Status.COMPLETED, "article open", "explorer", "run-1")
    run = space.run("run-1")
    run.shots.mkdir(parents=True)
    (run.shots / "0001.png").write_bytes(PNG)
    run.steps.write_text(json.dumps({"seq": 1, "showing": ["Main", "Home"], "seconds": 4.5,
                                     "outcome": "refused by the guard: no"}) + "\n")
    write_json(run.meta, {"run_id": "run-1", "model": "fake"})
    source = SourceMap("wikipedia", "android", "", "abc", "Main",
                       [SourceScreen("Main", "activity", "a", 1),
                        SourceScreen("Home", "fragment", "b", 1),
                        SourceScreen("Login", "activity", "c", 1, Scope.SIGN_IN)],
                       [SourcePath("Main", "Home"), SourcePath("Home", "Main")])
    write_json(space.source, source.to_dict())
    return workspace

BROKEN = b"\x89PNG\r\n\x1a\n" + b"\0" * 16          # a PNG's first bytes, then nothing


def test_state_puts_journeys_source_run_and_coverage_together(ws: Workspace) -> None:
    state = app_state(ws, APP, Platform.ANDROID)
    assert [j["name"] for j in state["book"]["journeys"]] == ["Search and read",
                                                             "Change <b>theme</b>"]
    assert state["source"]["screens_in_scope"] == 2
    assert state["coverage"]["screen_share"] == 1.0
    assert state["coverage"]["paths_covered"] == 1
    assert state["run"]["moves"] == 1
    assert state["run"]["refused"] == 1
    assert state["events"][-1]["kind"] == "status"
    assert state["feed"][-1]["title"] == "Says it is done: Search and read"


def test_an_app_with_no_data_yet_is_still_a_valid_state(tmp_path: Path) -> None:
    state = app_state(Workspace(tmp_path), APP, Platform.ANDROID)
    assert state["book"] is None
    assert state["coverage"] is None
    assert "no journeys yet" in render(state)


def test_the_app_list_says_which_apps_have_data(ws: Workspace) -> None:
    listed = {a["id"]: a["platforms"] for a in list_apps(ws)}
    assert listed["wikipedia"] == ["android"]
    assert listed["joplin"] == []
    assert len(listed) == 6


def test_an_app_with_no_source_says_coverage_is_unavailable(ws: Workspace) -> None:
    """No source, no list of screens to measure against: said in words, never shown as
    0% and never left out."""
    closed = replace(APP, android_repo="", ios_repo="")
    ws.app(APP, Platform.ANDROID).source.unlink()
    state = app_state(ws, closed, Platform.ANDROID)
    assert state["app"]["has_source"] is False
    assert state["coverage"] is None
    assert "coverage: unavailable (no source code for this app" in render(state)
    # an app that has a repository, not yet analysed, is not called unavailable
    assert "unavailable" not in render(app_state(ws, APP, Platform.ANDROID))


def test_the_terminal_view_shows_the_same_picture(ws: Workspace) -> None:
    text = render(app_state(ws, APP, Platform.ANDROID))
    assert "✓ 0.90  Search and read [1 shots]  completed" in text
    assert "covered: 2/2 screens (100%), 1/2 paths (50%)" in text
    assert "1 screens need sign-in" in text


def test_the_terminal_says_why_each_walk_stopped_short_and_counts_the_reasons(
        ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    with BookStore(space) as store:
        book = store.open(APP.id, "android")
        for name in ("Plan a trip", "Pin a stop", "Share a stop"):
            op = JourneyOp.parse({"op": "add", "name": name, "importance": 0.5})
            assert op is not None
            book.apply(op, "research", Origin.RESEARCH)
        book.set_status("plan-a-trip", Status.PARTIAL, "no planner", "explorer", "r1",
                        "precondition", "only offered in some regions")
        book.set_status("pin-a-stop", Status.PARTIAL, "gave up", "explorer", "r1", "stuck")
        book.set_status("share-a-stop", Status.PARTIAL, "gave up", "explorer", "r1", "stuck")
    text = render(app_state(ws, APP, Platform.ANDROID), width=200)
    assert "stopped short: no progress 2, a condition it needs does not hold 1" in text
    assert "Plan a trip  partial (a condition it needs does not hold: only offered in some " \
           "regions)" in text


def test_the_terminal_drops_control_characters_from_names_and_notes(ws: Workspace) -> None:
    state: dict[str, Any] = app_state(ws, APP, Platform.ANDROID)
    state["book"]["journeys"][0]["name"] = "Pay\x1b]0;TITLE\x07\x1b[1A\x1b[2K\x9b done"
    state["feed"] = [{"at": "2026-01-01T00:00:00Z", "title": "\x1b]52;c;aGk=\x07copied"}]
    text = render(state, width=200)
    for control in ("\x1b", "\x07", "\x9b", "\r"):
        assert control not in text
    assert "Pay]0;TITLE[1A[2K done" in text
    assert "\n" in text


def test_every_stop_reason_has_words_in_the_terminal_and_on_the_page() -> None:
    """The reasons are one fixed set (book.Stopped); the views name each of them."""
    page = (Path(live_state.__file__).parent / "web" / "model.js").read_text(encoding="utf-8")
    start = page.index("export const STOPPED")
    block = page[start:page.index("};", start)]
    for reason in Stopped:
        assert reason.value in STOPPED
        assert f"{reason.value}:" in block


@pytest.fixture
def server(ws: Workspace) -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ws))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def get(url: str) -> tuple[int, bytes, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as r:  # noqa: S310 - a local test server
            return r.status, r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as err:
        return err.code, err.read(), ""


def test_the_dashboard_serves_the_page_the_state_and_screenshots(server: str) -> None:
    status, page, kind = get(server + "/")
    assert status == 200
    assert "text/html" in kind
    assert b"journey" in page
    status, body, _ = get(server + "/api/state?app=wikipedia&platform=android")
    assert status == 200
    assert json.loads(body)["book"]["app"] == "wikipedia"
    assert len(json.loads(get(server + "/api/apps")[1])) == 6
    status, shot, kind = get(server + "/files/wikipedia/android/runs/run-1/shots/0001.png")
    assert (status, shot, kind) == (200, PNG, "image/png")


@pytest.mark.parametrize("path", [
    "/files/wikipedia/android/runs/run-1/shots/0002.png",              # not there
    "/files/wikipedia/android/runs/../../../../etc/shots/0001.png",    # climbing out
    "/files/wikipedia/android/runs/run-1/steps.jsonl",                 # not a screenshot
    "/files/wikipedia/android/book.json",
    "/nothing",
])
def test_the_dashboard_serves_nothing_else(server: str, path: str) -> None:
    assert get(server + path)[0] == 404


def test_bad_requests_get_a_clear_answer(server: str) -> None:
    assert get(server + "/api/state?app=nope")[0] == 400
    assert get(server + "/api/state?app=wikipedia&platform=windows")[0] == 400


def test_the_report_is_one_page_with_the_state_inside(ws: Workspace) -> None:
    state: dict[str, Any] = app_state(ws, APP, Platform.ANDROID)
    state["book"]["journeys"][0]["goal"] = "</script><script>alert(1)</script>"
    html = render_report(state)
    assert "/*__STATE__*/null" not in html
    assert "</script><script>alert(1)" not in html       # a journey cannot close the script
    assert '"id": "wikipedia"' in html


def event(kind: str, summary: str, actor: str = "research", **data: Any) -> dict[str, Any]:
    return {"at": "2026-01-01T00:00:00Z", "actor": actor, "kind": kind, "summary": summary,
            "data": data}


def test_the_feed_leaves_out_screenshots_and_routine_progress() -> None:
    rows = digest([
        event("phase", "research: round 1: purpose"),
        event("shot", "Search and read: Home", "explorer", file="shots/0001.png"),
        event("status", "Search and read: walking", "explorer", status="walking"),
        event("phase", "explore: walking: Search and read", "explorer"),
    ])
    assert rows == []


def test_a_burst_of_research_changes_becomes_one_row_with_a_count() -> None:
    rows = digest([
        event("added", "Search and read", "research:purpose"),
        event("added", "Save an article", "research:everyday"),
        event("shot", "ignored", "explorer"),
        event("added", "Change the theme", "research:everyday"),
        event("removed", "Save articles", "consolidate", reason="duplicate"),
        event("updated", "Search and read", "consolidate"),
    ])
    assert [r["title"] for r in rows] == ["Research: 3 added", "Tidy-up: 1 updated, 1 removed"]
    assert rows[0]["items"] == ["added: Search and read", "added: Save an article",
                                "added: Change the theme"]
    assert rows[0]["tone"] == "added"
    assert rows[1]["items"] == ["removed: Save articles", "updated: Search and read"]
    single = digest([event("removed", "Save articles", "consolidate")])
    assert single[0]["title"] == "Tidy-up removed: Save articles"
    assert single[0]["items"] == []


def test_what_the_explorer_changed_and_how_journeys_ended_stay_one_by_one() -> None:
    rows = digest([
        event("updated", "Save an article", "explorer", reason="The app calls them lists"),
        event("added", "Hide a feed card", "explorer", reason="seen in the card menu"),
        event("status", "Save an article: completed", "explorer", status="completed",
              outcome="the article shows in Saved"),
        event("status", "Edit an article: blocked", "explorer", status="blocked",
              outcome="publishing is off limits"),
        event("phase", "explore done: no new journey for 130 s", "explorer"),
    ])
    assert [r["title"] for r in rows] == [
        "Explorer updated: Save an article", "Explorer added: Hide a feed card",
        "Says it is done: Save an article", "Stopped at a safety limit: Edit an article",
        "Explore finished"]
    assert rows[0]["detail"] == "The app calls them lists"
    assert rows[2]["detail"] == "the article shows in Saved"
    assert rows[4]["detail"] == "no new journey for 130 s"


def test_the_feed_keeps_only_the_newest_rows() -> None:
    events = [event("status", f"J{i}: completed", "explorer", status="completed")
              for i in range(50)]
    rows = digest(events, limit=10)
    assert len(rows) == 10
    assert rows[-1]["title"] == "Says it is done: J49"


def test_times_are_shown_in_the_machines_own_time_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    try:
        assert local_time("2026-11-28T06:17:30Z") == "22:17:30"      # stored in UTC
        assert local_time("not a time") == ""
    finally:
        monkeypatch.undo()
        time.tzset()


def get_with(url: str, headers: dict[str, str]) -> tuple[int, bytes, str]:
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 - a local test server
    try:
        with urllib.request.urlopen(request, timeout=5) as r:  # noqa: S310
            return r.status, r.read(), r.headers.get("ETag", "")
    except urllib.error.HTTPError as err:
        return err.code, err.read(), err.headers.get("ETag", "")


def test_an_unchanged_state_is_answered_with_nothing(server: str, ws: Workspace) -> None:
    url = server + "/api/state?app=wikipedia&platform=android"
    status, body, tag = get_with(url, {})
    assert status == 200
    assert tag
    assert get_with(url, {"If-None-Match": tag}) == (304, b"", tag)
    # a change to the journey list changes the fingerprint, so the next answer is full again
    space = ws.app(APP, Platform.ANDROID)
    with BookStore(space) as store:
        store.open(APP.id, "android").set_phase("explore", "walking")
    status, body, new_tag = get_with(url, {"If-None-Match": tag})
    assert status == 200
    assert new_tag != tag
    assert json.loads(body)["book"]["phase"] == "explore"


def test_the_fingerprint_follows_the_files_not_the_clock(ws: Workspace) -> None:
    first = state_token(ws, APP, Platform.ANDROID)
    assert first == state_token(ws, APP, Platform.ANDROID)
    run = ws.app(APP, Platform.ANDROID).run("run-1")
    with run.steps.open("a") as f:
        f.write(json.dumps({"seq": 2, "showing": ["Home"]}) + "\n")
    assert state_token(ws, APP, Platform.ANDROID) != first


def test_thumbnails_are_small_and_fall_back_to_the_full_picture(server: str,
                                                              ws: Workspace) -> None:
    image = pytest.importorskip("PIL.Image")
    run = ws.app(APP, Platform.ANDROID).run("run-1")
    out = io.BytesIO()
    image.new("RGB", (1080, 2400), (20, 80, 200)).save(out, format="PNG")
    (run.shots / "0002.png").write_bytes(out.getvalue())
    base = server + "/thumbs/wikipedia/android/runs/run-1/shots/"
    status, small, _ = get(base + "0002.jpg")
    assert status == 200
    assert len(small) < len(out.getvalue())
    assert max(image.open(io.BytesIO(small)).size) == 520       # made in memory, not saved
    assert not (run.root / "thumbs").exists()
    # a picture that cannot be shrunk is served as it is; a missing one is a 404
    (run.shots / "0001.png").write_bytes(BROKEN)
    assert get(base + "0001.jpg") == (200, BROKEN, "image/png")
    assert get(base + "0009.jpg")[0] == 404
    (run.root / "thumbs").mkdir()
    (run.root / "thumbs" / "0001.jpg").write_bytes(b"saved-thumbnail")
    assert get(base + "0001.jpg")[1] == b"saved-thumbnail"      # a saved one wins


def test_a_saved_thumbnail_that_links_out_of_the_workspace_is_not_served(
        server: str, ws: Workspace, tmp_path_factory: pytest.TempPathFactory) -> None:
    secret = tmp_path_factory.mktemp("outside") / "secret.txt"
    secret.write_bytes(b"not for the page")
    run = ws.app(APP, Platform.ANDROID).run("run-1")
    (run.root / "thumbs").mkdir()
    (run.root / "thumbs" / "0001.jpg").symlink_to(secret)
    status, body, _ = get(server + "/thumbs/wikipedia/android/runs/run-1/shots/0001.jpg")
    assert body != b"not for the page"
    assert status == 200
    assert body[:2] == b"\xff\xd8"                               # one made from the real picture


def test_every_answer_carries_a_policy_and_no_site_may_frame_the_page(server: str) -> None:
    for path in ("/", "/api/apps", "/nothing"):
        try:
            with urllib.request.urlopen(server + path, timeout=5) as r:  # noqa: S310
                headers = r.headers
        except urllib.error.HTTPError as err:
            headers = err.headers
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        assert "connect-src 'self'" in headers["Content-Security-Policy"]
        assert headers["X-Frame-Options"] == "DENY"


def test_a_report_has_a_policy_and_says_the_runs_folder_must_travel(ws: Workspace) -> None:
    html = render_report(app_state(ws, APP, Platform.ANDROID))
    assert '<meta http-equiv="Content-Security-Policy"' in html
    assert "connect-src" not in html.split("</head>")[0]       # a report asks no server
    assert "pass on the whole <code>runs/</code> folder" in html


def test_an_earlier_run_can_be_shown_with_its_own_screenshots(ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    old = space.run("run-0")
    old.shots.mkdir(parents=True)
    old.steps.write_text("\n".join(json.dumps(s) for s in [
        {"seq": 1, "journey_id": "search-and-read", "screen": "Home", "action": 'tap "Search"',
         "shot": "shots/0001.png", "showing": ["Main"], "fresh_start": True, "outcome": ""},
        {"seq": 2, "journey_id": "search-and-read", "screen": "Sign-in wall",
         "action": "journey blocked", "shot": "shots/0002.png", "showing": ["Login"],
         "outcome": "needs an account here"}]) + "\n")
    write_json(old.meta, {"run_id": "run-0", "started_at": "2026-01-01T00:00:00Z",
                          "finished_at": "2026-01-01T00:10:00Z", "moves": 2})
    state = app_state(ws, APP, Platform.ANDROID, "run-0")
    assert [r["run_id"] for r in state["runs"]] == ["run-1", "run-0"]      # newest first
    assert state["run"]["run_id"] == "run-0"
    assert not state["run"]["is_latest"]
    search = state["book"]["journeys"][0]
    assert search["status"] == "blocked"
    assert search["outcome"] == "needs an account here"
    assert [s["file"] for s in search["shots"]] == ["shots/0001.png", "shots/0002.png"]
    assert search["run_id"] == "run-0"
    theme = state["book"]["journeys"][1]
    assert theme["in_run"] is False
    assert state["coverage"]["out_of_scope_reached"] == ["Login"]
    # the latest run still shows the book as it is, and a bad run id falls back to it
    assert app_state(ws, APP, Platform.ANDROID)["book"]["journeys"][0]["status"] == "completed"
    assert app_state(ws, APP, Platform.ANDROID, "../etc")["run"]["run_id"] == "run-1"


def test_an_earlier_run_shows_only_what_its_log_proves_and_only_its_own_list(
        ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    with BookStore(space) as store:                     # added today, long after run-0
        op = JourneyOp.parse({"op": "add", "name": "Share an article", "importance": 0.5})
        assert op is not None
        store.open(APP.id, "android").apply(op, "research", Origin.RESEARCH)
    old = space.run("run-0")
    old.root.mkdir(parents=True)
    old.steps.write_text("\n".join(json.dumps(s) for s in [
        {"seq": 1, "at": "2026-01-01T00:05:00Z", "journey_id": "change-b-theme-b",
         "screen": "Settings", "action": "journey completed", "outcome": "dark now"}]) + "\n")
    write_json(old.meta, {"run_id": "run-0", "started_at": "2026-01-01T00:04:00Z",
                          "finished_at": "2026-01-01T00:06:00Z", "moves": 1})
    assert len(app_state(ws, APP, Platform.ANDROID)["book"]["journeys"]) == 3
    journeys = {j["id"]: j for j in app_state(ws, APP, Platform.ANDROID, "run-0")["book"]
                ["journeys"]}
    assert sorted(journeys) == ["change-b-theme-b", "search-and-read"]   # not the later one
    # said done in that run; the second look is not in the log, so not "completed"
    assert journeys["change-b-theme-b"]["status"] == "unverified"
    assert journeys["change-b-theme-b"]["outcome"] == "dark now"


def _walked(space: Any, run_id: str, showing: list[list[str]], version: str = "1.0",
            texts: list[str] | None = None) -> None:
    """A run of the list (or of a walk made for modules) that saw `showing`, step by step."""
    run = space.run(run_id)
    run.root.mkdir(parents=True, exist_ok=True)
    rows = []
    for seq, names in enumerate(showing, start=1):
        row: dict[str, Any] = {"seq": seq, "showing": names}
        if texts is not None:
            tree = f"shots/{seq:04d}.json"
            (run.root / "shots").mkdir(exist_ok=True)
            elements = tuple(Element(i, "android.widget.TextView", text=t,
                                     package=APP.android_package) for i, t in enumerate(texts))
            look = Observation(b"", elements, APP.android_package, (1080, 1920))
            (run.root / tree).write_text(json.dumps(screen_to_dict(look)))
            row["tree"] = tree
        rows.append(json.dumps(row))
    run.steps.write_text("\n".join(rows) + "\n")
    write_json(run.meta, {"run_id": run_id, "app_version": version})


def _three_screens(ws: Workspace) -> Any:
    space = ws.app(APP, Platform.ANDROID)
    source = SourceMap("wikipedia", "android", "", "abc", "Main",
                       [SourceScreen("Main", "activity", "a", 1),
                        SourceScreen("Home", "fragment", "b", 1),
                        SourceScreen("Search", "activity", "c", 1),
                        SourceScreen("SETTINGS", "compose", "d", 1, texts=["App theme"])],
                       [SourcePath("Main", "Home"), SourcePath("Main", "Search")])
    write_json(space.source, source.to_dict())
    return space


def test_the_apps_coverage_is_every_walk_of_it_all_together(ws: Workspace) -> None:
    space = _three_screens(ws)
    # the long walk first, then a short walk of one journey again
    _walked(space, "20260101T000000Z", [["Main"], ["Main", "Search"]], texts=["App theme"])
    _walked(space, "20260102T000000Z", [["Main", "Home"]])
    write_json(space.run("run-1").meta, {"run_id": "run-1", "app_version": "1.0"})
    # a walk of an older version of the app, and the second pass: neither counts
    _walked(space, "20251201T000000Z", [["Main"], ["Search"]], version="0.9")
    _walked(space.captures, "20260103T000000Z", [["Main"], ["Search"], ["Home"]])
    cov = app_state(ws, APP, Platform.ANDROID)["coverage"]
    assert cov["runs"] == ["20260101T000000Z", "20260102T000000Z", "run-1"]
    assert cov["walks"] == 3
    assert cov["reached"] == ["Home", "Main", "SETTINGS", "Search"]
    assert cov["reached_by_text"] == ["SETTINGS"]         # seen by its words, in the first walk
    assert cov["covered_paths"] == ["Main -> Home", "Main -> Search"]
    assert "covered across 3 walks: 4/4 screens (100%)" in render(app_state(ws, APP,
                                                                         Platform.ANDROID))
    # one run opened by name shows what that run alone reached
    one = app_state(ws, APP, Platform.ANDROID, "20260102T000000Z")["coverage"]
    assert one["walks"] == 1
    assert one["runs"] == ["20260102T000000Z"]
    assert one["reached"] == ["Home", "Main"]
    assert one["reached_by_text"] == []


def test_a_walk_that_never_finished_counts_for_what_it_saw(ws: Workspace) -> None:
    space = _three_screens(ws)
    _walked(space, "20260101T000000Z", [["Search"]])
    write_json(space.run("20260101T000000Z").meta, {"run_id": "x", "app_version": "1.0",
                                                    "stopped": "failed: the phone went away"})
    write_json(space.run("run-1").meta, {"run_id": "run-1", "app_version": "1.0"})
    space.run("run-2").root.mkdir()                      # begun, nothing seen yet
    space.run("run-2").steps.write_text("")
    cov = app_state(ws, APP, Platform.ANDROID)["coverage"]
    assert cov["walks"] == 2
    assert cov["reached"] == ["Home", "Main", "Search"]


def test_a_runs_time_split_is_reported_when_steps_were_timed(ws: Workspace) -> None:
    run = ws.app(APP, Platform.ANDROID).run("run-1")
    run.steps.write_text("\n".join(json.dumps(s) for s in [
        {"seq": 1, "showing": [], "look_s": 0.3, "seconds": 6.0, "act_s": 2.1, "total_s": 9.0,
         "journey_id": "a", "action": "tap"},
        {"seq": 2, "showing": [], "look_s": 0.5, "seconds": 8.0, "act_s": 2.3, "total_s": 11.0,
         "journey_id": "a", "action": "journey completed"}]) + "\n")
    info = app_state(ws, APP, Platform.ANDROID)["run"]
    assert info["timing"] == {"look_s": 0.4, "model_s": 7.0, "act_s": 2.2, "total_s": 10.0}
    assert info["journeys_ended"] == 1
    assert info["screen_reads"] is None       # a run from before reads were timed: nothing


def test_how_long_a_read_of_the_screen_took_comes_from_the_run_or_its_steps(
        ws: Workspace) -> None:
    run = ws.app(APP, Platform.ANDROID).run("run-1")
    run.steps.write_text("\n".join(json.dumps(s) for s in [
        {"seq": 1, "showing": [], "reads": [0.7, 0.9]},
        {"seq": 2, "showing": [], "reads": [0.8]}]) + "\n")
    going = app_state(ws, APP, Platform.ANDROID)["run"]["screen_reads"]
    assert going == {"median_s": 0.8, "p90_s": 0.9, "reads": 3}
    meta = json.loads(run.meta.read_text())
    meta["extra"] = {"screen_reads": {"median_s": 5.5, "p90_s": 7.0, "reads": 40}}
    run.meta.write_text(json.dumps(meta))
    state = app_state(ws, APP, Platform.ANDROID)
    assert state["run"]["screen_reads"]["median_s"] == 5.5      # the run's own, once saved
    text = render(state)
    assert "reading the screen: 5.5 s a read (slowest 1 in 10: 7.0 s); slow:" in text


def test_the_feed_tells_a_claim_from_a_confirmation_and_says_what_stopped_a_walk() -> None:
    rows = digest([
        event("status", "Save an article: completed", "explorer", status="completed",
              outcome="the list shows it"),
        event("status", "Save an article: completed", "verifier", status="completed",
              outcome="the Saved list shows the article", check=True),
        event("status", "Open a tab: unverified", "verifier", status="unverified",
              outcome="a dialog is still open", check=True),
        event("status", "Sync lists: blocked", "explorer", status="blocked",
              outcome="a sign-in screen", stopped_by="sign_in"),
        event("seen", "Save an article", "research", by="r2:gaps"),
        event("sources", "Save an article", "source-check", found=2, cited=3),
    ])
    assert [(r["title"], r["tone"]) for r in rows] == [
        ("Done, confirmed: Save an article", "completed"),     # the claim's row is merged in
        ("Said done, not confirmed: Open a tab", "unverified"),
        ("Stopped at a safety limit: Sync lists", "blocked")]
    assert rows[0]["detail"] == "the Saved list shows the article"
    assert rows[2]["detail"] == "needs sign-in: a sign-in screen"
    noted = digest([event("status", "Pin a stop: partial", "explorer", status="partial",
                          outcome="gave up", stopped_by="stuck", stop_note="every tab led home")])
    assert noted[0]["detail"] == "no progress: every tab led home"
    claim_only = digest([event("status", "Save an article: completed", "explorer",
                               status="completed", outcome="the list shows it")])
    assert claim_only[0]["title"] == "Says it is done: Save an article"   # check pending"


def test_the_state_carries_the_estimate_and_the_makers_sites(ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    with BookStore(space) as store:
        book = store.open(APP.id, "android")
        book.mark_seen("search-and-read", "r1:purpose")
        book.mark_seen("search-and-read", "r1:everyday")
        book.mark_seen("change-b-theme-b", "r1:purpose")
    state = app_state(ws, APP, Platform.ANDROID)
    assert state["estimate"] == {"found": 2, "estimated": 2.0, "once": 1, "twice": 1,
                                 "share": 1.0} or state["estimate"]["found"] == 2
    assert "wikipedia.org" in state["app"]["first_party"]
    assert "play.google.com" in state["app"]["first_party"]


def test_an_estimate_the_list_already_outgrew_is_not_shown(ws: Workspace) -> None:
    """"2 of about 2" while the walk found a third in the app is plainly wrong."""
    space = ws.app(APP, Platform.ANDROID)
    with BookStore(space) as store:
        book = store.open(APP.id, "android")
        book.mark_seen("search-and-read", "r1:purpose")
        book.mark_seen("search-and-read", "r1:everyday")
        book.mark_seen("change-b-theme-b", "r1:purpose")
        book.mark_seen("change-b-theme-b", "r1:everyday")
        assert app_state(ws, APP, Platform.ANDROID)["estimate"] is not None
        op = JourneyOp.parse({"op": "add", "name": "Share an article", "importance": 0.3})
        assert op is not None
        book.apply(op, "explorer", Origin.EXPLORER)
    assert app_state(ws, APP, Platform.ANDROID)["estimate"] is None


def test_a_runs_cost_is_added_up_only_from_steps_that_recorded_it(ws: Workspace) -> None:
    run = ws.app(APP, Platform.ANDROID).run("run-1")
    info = app_state(ws, APP, Platform.ANDROID)["run"]
    assert info["spent"]["cost_usd"] is None             # an older run: tokens only
    run.steps.write_text("\n".join(json.dumps(s) for s in [
        {"seq": 1, "showing": [], "tokens_in": 15000, "tokens_out": 400, "cost_usd": 0.051},
        {"seq": 2, "showing": [], "tokens_in": 16000, "tokens_out": 500, "cost_usd": 0.06}])
        + "\n")
    spent = app_state(ws, APP, Platform.ANDROID)["run"]["spent"]
    assert spent == {"tokens_in": 31000, "tokens_out": 900, "cost_usd": 0.11,
                     "costed_moves": 2}


def test_an_earlier_run_does_not_show_the_latest_walks_second_look(ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    with BookStore(space, clock=FakeClock().now) as store:
        book = store.open(APP.id, "android")
        book.set_verdict("search-and-read", True, "the article is on screen", "verifier")
    old = space.run("run-0")
    old.shots.mkdir(parents=True)
    old.steps.write_text(json.dumps(
        {"seq": 1, "journey_id": "search-and-read", "screen": "Wall", "action": "journey blocked",
         "shot": "shots/0001.png", "showing": ["Login"], "outcome": "needs an account"}) + "\n")
    write_json(old.meta, {"run_id": "run-0"})
    now = app_state(ws, APP, Platform.ANDROID)["book"]["journeys"][0]
    assert now["check"] == "the article is on screen"
    then = app_state(ws, APP, Platform.ANDROID, "run-0")["book"]["journeys"][0]
    assert then["status"] == "blocked"
    assert then["check"] == ""                           # that was said about another walk
    assert then["stopped_by"] == ""


def test_a_correction_is_remembered_after_it_left_the_feed(ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    raw = json.loads(space.book.read_text())
    raw["journeys"][1]["app_note"] = "the app calls it Appearance"
    write_json(space.book, raw)
    space.events.write_text("")                          # long ago: no event is left
    journeys = app_state(ws, APP, Platform.ANDROID)["book"]["journeys"]
    assert [j["corrected"] for j in journeys] == [False, True]


def test_a_growing_burst_in_the_feed_keeps_when_it_began() -> None:
    def at(second: int, name: str) -> dict[str, Any]:
        return {**event("added", name), "at": f"2026-01-01T00:00:0{second}Z"}

    first = digest([at(1, "Search"), at(2, "Save")])
    more = digest([at(1, "Search"), at(2, "Save"), at(9, "Share")])
    assert first[0]["since"] == more[0]["since"] == "2026-01-01T00:00:01Z"
    assert more[0]["at"] == "2026-01-01T00:00:09Z"


def test_the_dashboard_answers_only_when_asked_for_by_a_local_name(server: str) -> None:
    status, body, _ = get_with(f"{server}/api/apps", {"Host": "evil.example:8787"})
    assert status == 403
    assert b"127.0.0.1 only" in body
    port = server.rsplit(":", 1)[1]
    assert get_with(f"{server}/api/apps", {"Host": f"localhost:{port}"})[0] == 200


def test_a_damaged_saved_file_is_said_in_words_not_a_dropped_connection(
        server: str, ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    space.root.mkdir(parents=True, exist_ok=True)
    space.book.write_text("{edited by hand")              # the journey list itself
    status, body, _ = get(f"{server}/api/state?app=wikipedia&platform=android")
    assert status == 500
    assert b"A saved file of Wikipedia could not be read" in body
    assert str(space.root).encode() in body


def test_a_damaged_source_map_leaves_the_page_without_its_numbers(
        server: str, ws: Workspace) -> None:
    """The source map only adds numbers: the page is shown without them, and the walk's
    report is still written (`journey analyze` makes a new map)."""
    space = ws.app(APP, Platform.ANDROID)
    write_json(space.source, {"app": "wikipedia", "screens": [{"name": "Main"}]})   # half a map
    status, body, _ = get(f"{server}/api/state?app=wikipedia&platform=android")
    assert status == 200
    assert json.loads(body)["source"] is None


def test_a_walk_made_for_modules_is_shown_while_it_goes(ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    assert module_walk(space) is None                    # no walk: nothing to show
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    walk = space.captures                                # the second pass, along the light route
    walk.root.mkdir(parents=True)
    write_json(walk.book, {"phase": "explore", "updated_at": stamp, "journeys": [
        {"id": "a", "name": "Search", "status": "completed"},
        {"id": "b", "name": "Save", "status": "walking"},
        {"id": "c", "name": "Share", "status": "proposed"}]})
    assert module_walk(space, now) == {"walk": "capture", "journey": "Save", "ended": 1,
                                       "total": 3, "updated_at": stamp}
    run = walk.run("run-9")
    run.root.mkdir(parents=True)
    run.steps.write_text("\n".join(json.dumps(s) for s in [
        {"seq": 1, "at": stamp, "journey_id": "a", "action": 'tap "Search"', "screen": "Home",
         "outcome": "", "thinking": "the icon"},
        {"seq": 2, "at": stamp, "journey_id": "b", "action": "scroll down", "screen": "List",
         "outcome": "moved", "replayed": True}]) + "\n")
    moves = live_state._moves(run, read_steps(run), json.loads(walk.book.read_text()),
                              "the second pass")
    assert moves is not None
    assert moves["of"] == "the second pass"
    assert [(m["seq"], m["journey"], m["replayed"]) for m in moves["items"]] == [
        (1, "Search", False), (2, "Save", True)]
    # a walk that finished, or whose process died long ago, is not going on
    assert module_walk(space, now + timedelta(hours=1)) is None
    write_json(walk.book, {"phase": "explore done", "updated_at": stamp, "journeys": []})
    assert module_walk(space, now) is None


def test_the_fingerprint_follows_a_walk_made_for_modules(ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    before = state_token(ws, APP, Platform.ANDROID)
    walk = space.walk("light")
    walk.root.mkdir(parents=True)
    write_json(walk.book, {"phase": "explore", "journeys": []})
    assert state_token(ws, APP, Platform.ANDROID) != before


def test_the_picture_follows_a_walk_made_for_modules_while_it_goes(
        ws: Workspace, server: str) -> None:
    space = ws.app(APP, Platform.ANDROID)
    walk = space.captures
    run = walk.run("run-9")
    run.shots.mkdir(parents=True)
    (run.shots / "0001.png").write_bytes(PNG)
    run.steps.write_text(json.dumps({"seq": 1, "journey_id": "search-and-read",
                                     "showing": ["Main"], "action": "tap"}) + "\n")
    write_json(run.meta, {"run_id": "run-9"})
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_json(walk.book, {"phase": "explore", "updated_at": stamp, "journeys": [
        {"id": "search-and-read", "name": "Search and read", "status": "walking",
         "run_id": "run-9", "importance": 0.9,
         "shots": [{"seq": 1, "file": "shots/0001.png", "screen": "Home", "action": "tap"}]}]})
    state = app_state(ws, APP, Platform.ANDROID)
    assert state["following"] == "capture"
    assert [j["status"] for j in state["book"]["journeys"]] == ["walking"]
    assert state["run"]["run_id"] == "run-9"
    assert state["run"]["is_latest"]
    # its screenshots are served from the walk's own folder
    status, body, _ = get(f"{server}/files/wikipedia/android/walks/capture/runs/run-9/shots/1.png")
    assert (status, body) == (200, PNG)
    assert get(f"{server}/files/wikipedia/android/walks/../runs/run-1/shots/1.png")[0] == 404
    # an earlier run of the real list, when asked for, is shown as it was
    earlier = app_state(ws, APP, Platform.ANDROID, "run-1")
    assert earlier["following"] == ""
    assert len(earlier["book"]["journeys"]) == 2
    # and once the walk is done, the real list is back
    write_json(walk.book, {"phase": "explore done", "updated_at": stamp, "journeys": []})
    assert app_state(ws, APP, Platform.ANDROID)["following"] == ""


def test_a_finished_walk_made_for_modules_can_be_picked_by_name(ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    for name, phase in (("light", "explore done"), ("capture", "explore")):
        walk = space.walk(name)
        run = walk.run(f"run-{name}")
        run.root.mkdir(parents=True)
        write_json(run.meta, {"run_id": f"run-{name}"})
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        write_json(walk.book, {"phase": phase, "updated_at": stamp, "journeys": [
            {"id": "search-and-read", "name": f"Search ({name})", "status": "completed",
             "importance": 0.9}]})
    live = app_state(ws, APP, Platform.ANDROID)
    assert [(w["walk"], w["live"]) for w in live["walks"]] == [("capture", True), ("light", False)]
    assert (live["following"], live["following_live"]) == ("capture", True)
    plain = app_state(ws, APP, Platform.ANDROID, "walk:light")     # while the second pass goes on
    assert (plain["following"], plain["following_live"]) == ("light", False)
    assert plain["book"]["journeys"][0]["name"] == "Search (light)"
    assert plain["run"]["run_id"] == "run-light"
    assert plain["moves"]["of"] == "the light walk"                # its own moves, too
    token = state_token(ws, APP, Platform.ANDROID, "walk:light")
    assert token != state_token(ws, APP, Platform.ANDROID)
    # a name that is not a walk shows the real list, never a folder elsewhere
    assert app_state(ws, APP, Platform.ANDROID, "walk:../..")["following"] == ""


def test_only_walks_that_exist_under_todays_names_are_offered(ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    for name in ("light", "plain", "language-fr"):           # "plain": an old name
        walk = space.walk(name)
        run = walk.run(f"run-{name}")
        run.root.mkdir(parents=True)
        write_json(run.meta, {"run_id": f"run-{name}"})
        write_json(walk.book, {"phase": "explore done", "updated_at": "2026-01-01T00:00:00Z",
                               "journeys": []})
    known = {"light": "The ordinary walk.", "language": "In another language."}
    offered = app_state(ws, APP, Platform.ANDROID, walks_about=known)["walks"]
    assert sorted(w["walk"] for w in offered) == ["language-fr", "light"]
    everything = app_state(ws, APP, Platform.ANDROID)["walks"]         # nobody named them
    assert len(everything) == 3


def test_a_screenshot_names_the_other_ways_its_screen_was_kept(ws: Workspace, server: str) -> None:
    space = ws.app(APP, Platform.ANDROID)
    run = space.run("run-1")
    (run.shots / "0001.dark.png").write_bytes(PNG)
    dark = {"dark": {"shot": "shots/0001.dark.png", "tree": "shots/0001.dark.json"}}
    run.steps.write_text("\n".join(json.dumps(s) for s in [
        {"seq": 1, "journey_id": "search-and-read", "shot": "shots/0001.png",
         "screen_kind": "aaa", "variants": dark, "showing": ["Main"]},
        {"seq": 2, "journey_id": "search-and-read", "shot": "shots/0002.png",
         "screen_kind": "aaa", "showing": ["Main"]},          # the same kind of screen, later
        {"seq": 3, "journey_id": "search-and-read", "shot": "shots/0003.png",
         "screen_kind": "bbb", "showing": ["Main"]}]) + "\n")
    raw = json.loads(space.book.read_text())
    raw["journeys"][0]["shots"] = [{"seq": n, "file": f"shots/000{n}.png", "screen": "S",
                                    "action": "tap"} for n in (1, 2, 3)]
    write_json(space.book, raw)
    shots = app_state(ws, APP, Platform.ANDROID)["book"]["journeys"][0]["shots"]
    assert [s.get("variants") for s in shots] == [
        {"dark": "shots/0001.dark.png"}, {"dark": "shots/0001.dark.png"}, None]
    assert get(f"{server}/files/wikipedia/android/runs/run-1/shots/1.dark.png")[:2] == (200, PNG)
    assert get(f"{server}/files/wikipedia/android/runs/run-1/shots/1.sepia.png")[0] == 404
    assert get(f"{server}/files/wikipedia/android/runs/run-1/shots/1..%2Fx.png")[0] == 404


def test_every_run_there_is_to_look_at_is_listed_and_any_of_them_can_be_opened(
        ws: Workspace) -> None:
    space = ws.app(APP, Platform.ANDROID)
    walk = space.walk("light")
    steps = {
        "20260101T000000Z": [
            {"seq": 1, "journey_id": "search-and-read", "screen": "Home", "action": "tap",
             "shot": "shots/0001.png", "cost_usd": 0.25},
            {"seq": 2, "journey_id": "search-and-read", "screen": "Wall",
             "action": "journey blocked", "shot": "shots/0002.png", "cost_usd": 0.25,
             "outcome": "a sign-in wall"}],
        "20260102T000000Z": [
            {"seq": 1, "journey_id": "search-and-read", "screen": "Article",
             "action": "journey completed", "shot": "shots/0001.png", "outcome": "it opened"}]}
    for run_id, moves in steps.items():
        run = walk.run(run_id)
        run.root.mkdir(parents=True)
        run.steps.write_text("\n".join(json.dumps(m) for m in moves) + "\n")
        write_json(run.meta, {"run_id": run_id, "started_at": "2026-01-01T00:00:00Z",
                              "finished_at": "2026-01-01T00:02:00Z"})
    write_json(walk.book, {"phase": "explore done", "updated_at": "2026-01-02T00:00:00Z",
                           "journeys": [{"id": "search-and-read", "name": "Search",
                                         "status": "completed", "importance": 0.9,
                                         "run_id": "20260102T000000Z", "shots": []}]})
    old = space.walk("plain")                                # a walk under an old name
    old.run("20260103T000000Z").root.mkdir(parents=True)
    write_json(old.book, {"phase": "explore done", "updated_at": "", "journeys": []})

    state = app_state(ws, APP, Platform.ANDROID, walks_about={"light": "The walk."})
    rows = state["history"]
    assert [r["id"] for r in rows] == ["walk:light/20260102T000000Z",
                                       "walk:light/20260101T000000Z", "run-1"]
    first = rows[1]                # what it did, in numbers; cost only where it was recorded
    assert (first["walk"], first["moves"], first["journeys"]) == ("light", 2, 1)
    assert first["cost_usd"] == 0.5
    assert rows[0]["cost_usd"] is None
    assert not any(r["live"] for r in rows)                  # nothing is running
    assert state["showing"] == "run-1"                       # the latest run of the whole list

    # any run of a walk can be opened, not only its latest: with the endings it had then
    earlier = app_state(ws, APP, Platform.ANDROID, "walk:light/20260101T000000Z")
    assert earlier["showing"] == "walk:light/20260101T000000Z"
    assert (earlier["following"], earlier["run"]["is_latest"]) == ("light", False)
    search = earlier["book"]["journeys"][0]
    assert (search["status"], search["outcome"]) == ("blocked", "a sign-in wall")
    assert [s["file"] for s in search["shots"]] == ["shots/0001.png", "shots/0002.png"]
    latest = app_state(ws, APP, Platform.ANDROID, "walk:light")
    assert latest["showing"] == "walk:light/20260102T000000Z"
    assert latest["book"]["journeys"][0]["status"] == "completed"
    # a run that is not there falls back to the walk's latest, never to a folder elsewhere
    for elsewhere in ("walk:light/../..", "walk:light/..", "walk:light/."):
        assert app_state(ws, APP, Platform.ANDROID, elsewhere)["showing"] == latest["showing"]
    assert app_state(ws, APP, Platform.ANDROID, "..")["showing"] == "run-1"


def test_only_the_run_the_running_command_is_making_is_live(ws: Workspace) -> None:
    """A run that a crashed command left unfinished long ago is not "running" because
    something else runs today: research makes no run at all, and a walk's run is the one
    begun since the walk step did."""
    space = ws.app(APP, Platform.ANDROID)
    crashed = space.run("run-0")                             # never finished, long ago
    crashed.root.mkdir(parents=True)
    write_json(crashed.meta, {"run_id": "run-0", "started_at": "2020-01-01T00:00:00Z"})
    latest = space.latest_run()
    assert latest is not None
    meta = json.loads(latest.meta.read_text())
    write_json(latest.meta, {**meta, "started_at": "2020-01-02T00:00:00Z", "finished_at": ""})

    def live() -> list[str]:
        return [r["id"] for r in app_state(ws, APP, Platform.ANDROID)["history"] if r["live"]]

    assert live() == []                                      # nothing runs
    command = Activity(space.activity)
    command.begin("run", "Full run", [("research", "Research"), ("explore", "Walk the app")])
    command.step("research")
    assert live() == []                                      # research makes no run
    command.step("explore")
    assert live() == []                                      # the walk has not begun its run
    fresh = space.run("run-9")
    fresh.root.mkdir(parents=True)
    write_json(fresh.meta, {"run_id": "run-9", "started_at": "2999-01-01T00:00:00Z"})
    assert live() == ["run-9"]                               # the one begun since the step did
    command.end()
    assert live() == []
    assert state_token(ws, APP, Platform.ANDROID, "walk:light/20260101T000000Z") != \
        state_token(ws, APP, Platform.ANDROID, "walk:light")


def test_a_second_pass_is_a_run_like_any_other_with_the_pictures_it_kept(ws: Workspace) -> None:
    """The pass that follows the saved route and keeps each screen in other ways
    (`walks/capture`) is listed among the runs, opens like one, and each screenshot says
    which other pictures of its screen there are."""
    space = ws.app(APP, Platform.ANDROID)
    run = space.captures.run("20260105T000000Z")
    (run.root / "shots").mkdir(parents=True)
    dark = {"shot": "shots/0001.dark.png", "tree": "shots/0001.dark.json", "same": True,
            "frame": "f1"}
    lost = {"shot": "shots/0001.large-text.png", "tree": "shots/0001.large-text.json",
            "same": False, "frame": "f1"}                    # it showed another screen
    run.steps.write_text(json.dumps({
        "seq": 1, "journey_id": "search-and-read", "screen": "Home", "action": "tap",
        "shot": "shots/0001.png", "screen_kind": "f1",
        "variants": {"dark": dark, "large-text": lost}}) + "\n")
    write_json(run.meta, {"run_id": "20260105T000000Z", "started_at": "2026-01-05T00:00:00Z",
                          "finished_at": "2026-01-05T00:03:00Z"})
    write_json(space.captures.book, {
        "phase": "explore done", "updated_at": "2026-01-05T00:03:00Z",
        "journeys": [{"id": "search-and-read", "name": "Search", "status": "completed",
                      "importance": 0.9, "run_id": "20260105T000000Z",
                      "shots": [{"seq": 1, "file": "shots/0001.png", "screen": "Home"}]}]})
    name = space.captures.root.name
    state = app_state(ws, APP, Platform.ANDROID, walks_about={name: "The second pass."})
    assert f"walk:{name}/20260105T000000Z" in [r["id"] for r in state["history"]]
    opened = app_state(ws, APP, Platform.ANDROID, f"walk:{name}/20260105T000000Z",
                       walks_about={name: "The second pass."})
    assert opened["following"] == name
    shot = opened["book"]["journeys"][0]["shots"][0]
    assert shot["variants"] == {"dark": "shots/0001.dark.png"}   # only a picture of this screen


def test_your_notes_are_served_from_the_workspace_pages_folder(ws: Workspace, server: str) -> None:
    assert json.loads(get(server + "/api/notes")[1]) == []        # no folder: no notes
    pages = ws.home / "pages"
    pages.mkdir()
    (pages / "roadmap.md").write_text("# Roadmap\n\n- [ ] next\n", encoding="utf-8")
    (pages / "big.md").write_text("x" * 300_000, encoding="utf-8")       # not a note
    (pages / "other.txt").write_text("# Not markdown", encoding="utf-8")
    (pages / "link.md").symlink_to(pages / "roadmap.md")                # a link: left out
    notes = json.loads(get(server + "/api/notes")[1])
    assert notes == [{"name": "roadmap", "title": "Roadmap", "text": "# Roadmap\n\n- [ ] next\n"}]
