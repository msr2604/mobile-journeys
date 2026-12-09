"""A dashboard that outlives its code, and saved files written by a newer journey.

`journey serve` can run for days. When journey changes on disk meanwhile, the server must
say so (so the page can ask for a restart) and must answer every failure in words; the
saved files it reads must load when a newer journey added fields to them.
"""

import json
import os
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from journey_core.book import Book, BookStore, JourneyOp, Origin, Status, write_json
from journey_core.book.model import Journey
from journey_core.testing import FakeClock
from journey_core.workspace import Workspace

from journey.catalog import Platform, find_app
from journey.lessons.lesson import Lesson, LessonBook
from journey.live import app_state
from journey.live import server as live_server
from journey.live.server import UPDATED, CodeWatch, code_stamp, make_handler
from journey.source import SourceMap

APP = find_app("wikipedia")


class Stamps:
    """A fake fingerprint of the code: whatever the test says it is now, counting looks."""

    def __init__(self) -> None:
        self.now = "v1"
        self.looks = 0

    def __call__(self) -> str:
        self.looks += 1
        return self.now


# ---- noticing that journey changed on disk ---------------------------------------------

def test_the_code_watch_notices_new_code_and_looks_at_most_every_few_seconds() -> None:
    stamps, clock = Stamps(), FakeClock()
    watch = CodeWatch(stamps, clock, every=3.0)
    assert not watch.newer()
    stamps.now = "v2"                         # journey updated on disk
    assert not watch.newer()                  # not looked again yet: the last look holds
    assert stamps.looks == 1
    clock.advance(3)
    assert watch.newer()
    assert stamps.looks == 2
    clock.advance(1)
    assert watch.newer()                      # stays newer, and is not looked at again
    assert stamps.looks == 2


def test_code_put_back_as_it_was_is_not_newer() -> None:
    stamps, clock = Stamps(), FakeClock()
    watch = CodeWatch(stamps, clock, every=1.0)
    stamps.now = "v2"
    clock.advance(1)
    assert watch.newer()
    stamps.now = "v1"
    clock.advance(1)
    assert not watch.newer()


def test_the_codes_fingerprint_follows_its_files(tmp_path: Path) -> None:
    (tmp_path / "live" / "web").mkdir(parents=True)
    module = tmp_path / "live" / "state.py"
    module.write_text("x = 1\n")
    (tmp_path / "live" / "web" / "app.js").write_text("let x;\n")
    first = code_stamp(tmp_path)
    assert code_stamp(tmp_path) == first

    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "state.cpython-313.pyc").write_bytes(b"\0")
    (tmp_path / "notes.txt").write_text("not code")
    assert code_stamp(tmp_path) == first      # compiled copies and other files do not count

    stat = module.stat()
    os.utime(module, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    touched = code_stamp(tmp_path)
    assert touched != first                   # changed in place

    (tmp_path / "live" / "progress.py").write_text("y = 2\n")
    added = code_stamp(tmp_path)
    assert added != touched                   # a module moved in
    (tmp_path / "live" / "progress.py").unlink()
    assert code_stamp(tmp_path) == touched    # and out again

    (tmp_path / "live" / "web" / "app.js").write_text("let x, y;\n")
    assert code_stamp(tmp_path) != touched    # the page's own files count too


def test_the_real_fingerprint_covers_journeys_own_package() -> None:
    assert len(code_stamp()) == 16
    assert (live_server.CODE_ROOT / "live" / "server.py").is_file()


# ---- what the server says -----------------------------------------------------------------

@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    workspace = Workspace(tmp_path)
    book = BookStore(workspace.app(APP, Platform.ANDROID), clock=FakeClock().now).open(
        APP.id, "android")
    op = JourneyOp.parse({"op": "add", "name": "Search and read", "steps": ["open"],
                          "sources": ["https://example.org/help"]})
    assert op is not None
    book.apply(op, "research", Origin.RESEARCH)
    return workspace


def serving(ws: Workspace, watch: CodeWatch | None) -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ws, code_watch=watch))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def code() -> tuple[Stamps, FakeClock]:
    return Stamps(), FakeClock()


@pytest.fixture
def server(ws: Workspace, code: tuple[Stamps, FakeClock]) -> Iterator[str]:
    yield from serving(ws, CodeWatch(*code, every=1.0))


def fetch(url: str, headers: dict[str, str] | None = None) -> tuple[int, bytes, dict[str, str]]:
    request = urllib.request.Request(url, headers=headers or {})  # noqa: S310 - local server
    try:
        with urllib.request.urlopen(request, timeout=5) as r:  # noqa: S310 - local server
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read(), dict(err.headers)


STATE = "/api/state?app=wikipedia&platform=android"


def test_each_state_says_whether_the_code_on_disk_is_newer(
        server: str, code: tuple[Stamps, FakeClock], capsys: pytest.CaptureFixture[str]) -> None:
    status, body, headers = fetch(server + STATE)
    assert status == 200
    assert json.loads(body)["code"] == {"newer": False}
    assert "X-Journey-Code" not in headers
    tag = headers["ETag"]

    stamps, clock = code
    stamps.now = "v2"
    clock.advance(1)
    # the page holds the old picture's tag: it must still hear that the code is newer
    status, body, headers = fetch(server + STATE, {"If-None-Match": tag})
    assert status == 200
    assert json.loads(body)["code"] == {"newer": True}
    assert headers["X-Journey-Code"] == "newer"
    assert headers["ETag"] != tag
    assert UPDATED in capsys.readouterr().out          # the terminal is told, once
    fetch(server + STATE)
    assert UPDATED not in capsys.readouterr().out


def test_a_failure_with_newer_code_says_to_restart(
        server: str, ws: Workspace, code: tuple[Stamps, FakeClock]) -> None:
    space = ws.app(APP, Platform.ANDROID)
    space.root.mkdir(parents=True, exist_ok=True)
    space.book.write_text("{edited by hand")
    stamps, clock = code
    stamps.now = "v2"
    clock.advance(1)
    status, body, headers = fetch(server + STATE)
    assert status == 500
    assert b"A saved file of Wikipedia could not be read" in body
    assert UPDATED.encode() in body
    assert headers["X-Journey-Code"] == "newer"


def test_code_that_fails_under_the_server_is_answered_in_words(
        server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A part loaded late that moved away: the page gets a 500 with the reason, never a
    dropped connection (which it would read as a server that is gone)."""
    def moved(*_: object, **__: object) -> None:
        raise ModuleNotFoundError("No module named 'journey.live.gone'")

    monkeypatch.setattr(live_server, "app_state", moved)
    status, body, _ = fetch(server + STATE)
    assert status == 500
    assert b"ModuleNotFoundError" in body
    assert b"journey.live.gone" in body


def test_a_server_without_a_watch_never_says_newer(ws: Workspace) -> None:
    for url in serving(ws, None):
        status, body, headers = fetch(url + STATE)
        assert status == 200
        assert json.loads(body)["code"] == {"newer": False}
        assert "X-Journey-Code" not in headers


# ---- saved files from a newer journey -------------------------------------------------------

LATER = {"added_later": {"by": "a newer journey"}}


def test_a_source_map_with_fields_it_does_not_know_loads() -> None:
    raw = {"schema": 2, "app": "wikipedia", "platform": "android", "root": "", "commit": "abc",
           "start": "Main", **LATER,
           "screens": [{"name": "Main", "kind": "activity", "file": "a", "line": 1,
                        "scope": "in", **LATER}],
           "paths": [{"src": "Main", "dst": "Main", "scope": "in", **LATER}]}
    source = SourceMap.from_dict(raw)
    assert [s.name for s in source.screens] == ["Main"]
    assert source.paths[0].dst == "Main"


def test_a_journey_list_with_fields_it_does_not_know_loads() -> None:
    journey = {"id": "search", "name": "Search", "status": "completed", **LATER,
               "shots": [{"seq": 1, "file": "shots/0001.png", "screen": "Home",
                          "action": "tap", **LATER}],
               "evidence": [{"source": "https://example.org", **LATER}],
               "conditions": [{"kind": "region", "detail": "US only", **LATER}]}
    loaded = Journey.from_dict(journey)
    assert loaded.status is Status.COMPLETED
    assert loaded.shots[0].file == "shots/0001.png"
    book = Book.from_dict({"app": "wikipedia", "platform": "android", **LATER,
                           "journeys": [journey]})
    assert [j.id for j in book.journeys] == ["search"]


def test_lessons_with_fields_they_do_not_know_load(tmp_path: Path) -> None:
    lesson = {"id": "explorer-x", "area": "explorer", "title": "Look twice", **LATER}
    assert Lesson.from_dict(lesson).title == "Look twice"
    write_json(tmp_path / "lessons.json", {"lessons": [lesson], **LATER})
    assert [x.id for x in LessonBook(tmp_path / "lessons.json").all()] == ["explorer-x"]


def test_the_dashboard_reads_saved_files_with_fields_it_does_not_know(ws: Workspace) -> None:
    """Every file behind the picture, each with a field a newer journey added."""
    space = ws.app(APP, Platform.ANDROID)
    saved = json.loads(space.book.read_text(encoding="utf-8"))
    saved["journeys"][0]["shots"] = [{"seq": 1, "file": "shots/0001.png", "screen": "Home",
                                      "action": "tap", **LATER}]
    write_json(space.book, {**saved, **LATER})
    write_json(space.source, {"app": "wikipedia", "platform": "android", "commit": "abc",
                              "start": "Main", **LATER,
                              "screens": [{"name": "Main", "kind": "activity", "file": "a",
                                           "line": 1, "scope": "in", **LATER}],
                              "paths": [{"src": "Main", "dst": "Main", "scope": "in", **LATER}]})
    run = space.run("run-1")
    run.root.mkdir(parents=True)
    write_json(run.meta, {"run_id": "run-1", "started_at": "2026-11-29T10:00:00Z", **LATER})
    run.steps.write_text(json.dumps({"seq": 1, "showing": ["Main"], **LATER}) + "\n")
    write_json(space.results, {"at": "2026-11-29T11:00:00Z", **LATER,
                               "journeys": {"search-and-read": {"found": [], **LATER}}})
    write_json(ws.lessons, {"lessons": [{"id": "x", "area": "explorer", "title": "t",
                                         **LATER}]})

    picture = app_state(ws, APP, Platform.ANDROID)
    assert picture["source"]["screens"] == 1
    assert picture["run"]["run_id"] == "run-1"
    assert picture["runs"][0]["run_id"] == "run-1"
    assert picture["results"]["journeys"]["search-and-read"]["found"] == []
    assert picture["coverage"] is not None
    assert picture["lessons"]["to_review"] == 1
