"""The live dashboard: a small local web server over the workspace. Read-only.

    /                         the dashboard page
    /api/apps                 the catalog and which apps have data
    /api/notes                your own notes, shown as tabs (Markdown pages in the
                              workspace's pages/ folder)
    /api/state?app=&platform=&run=   one app's live picture (journey.live.state)
    /files/<app>/<platform>/runs/<run>/shots/<n>.png    a screenshot, full size
    /thumbs/<app>/<platform>/runs/<run>/shots/<n>.jpg   the same, small
    /files/<app>/<platform>/walks/<walk>/runs/...      the same, from a walk made for modules
    /files/.../shots/<n>.dark.png                      the same screen as the walk kept it
                                                       another way (dark, large-text...)

It binds to 127.0.0.1 only, answers only when it is asked for by a local name (so a web
page elsewhere cannot reach it through a host name that points here), serves nothing but
the routes above (files only from inside the workspace), and never writes.

The page asks for the state every couple of seconds. The answer carries an `ETag`, a
fingerprint of the files behind it; when the page sends that tag back and nothing changed,
the answer is an empty "304 Not Modified" and the picture is not even rebuilt.

A server that runs for days can outlive the code it was started from: journey is updated
on disk while the old code stays in memory, and a part it loads late, or a saved file in
a newer shape, then fails. So the server notes a fingerprint of journey's own files when it
starts (`CodeWatch`), looks again every few seconds when asked, and says in each state
answer whether the code on disk is newer (`code.newer`, and on a failed answer a line
saying so). The page then asks for a restart. It does not restart itself: the dashboard
starts no program, itself included, and code caught half-way through an update could not
even start again.
"""

import contextlib
import hashlib
import importlib.util
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from functools import lru_cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from journey_core.errors import JourneyError
from journey_core.imaging import shrink_to_jpeg
from journey_core.workspace import SHOT_PATH, THUMBS, Workspace

from journey.catalog import Platform, find_app
from journey.live.page import build_page
from journey.live.state import JudgedOn, app_state, list_apps, state_token

log = logging.getLogger(__name__)

LOCAL_NAMES = ("127.0.0.1", "localhost", "::1")
# A second line of defence: the page loads nothing from anywhere else, asks only this
# server, and no other site may frame it. Its script and style are inline, in the page.
POLICY = ("default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
          "script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; "
          "form-action 'none'; frame-ancestors 'none'")
_SHOT = re.compile(rf"^/(files|{THUMBS})/{SHOT_PATH}")
THUMB_SIDE = 520
NOTES = "pages"                  # your own notes: workspace/pages/*.md, shown as tabs
NOTE_BYTES = 200_000
CODE_ROOT = Path(__file__).resolve().parents[1]      # journey's own package folder
# The packages journey is made of besides its own: a change to any of them on disk (an
# editable install, a pip upgrade) is a change to the code this server runs.
SISTERS = ("journey_core", "journey_finder", "journey_walker", "a11y_lens", "mobile_screen_graph")


def code_roots() -> tuple[Path, ...]:
    """journey's own package folder and each installed sister package's."""
    roots = [CODE_ROOT]
    for name in SISTERS:
        spec = importlib.util.find_spec(name)
        if spec is not None and spec.submodule_search_locations:
            roots.append(Path(next(iter(spec.submodule_search_locations))).resolve())
    return tuple(roots)
CODE_FILES = ("*.py", "*.js", "*.html", "*.css", "*.toml")
CODE_CHECK_SECONDS = 3.0
UPDATED = ("journey was updated on disk since this dashboard started: restart it "
           "(Ctrl-C in its terminal, then journey serve again).")


def code_stamp(*roots: Path) -> str:
    """A fingerprint of journey's code on disk (`roots`: its own package and the sister
    packages', by default): every source file's path, size and modification time. A file
    added, removed or changed gives another fingerprint."""
    parts = []
    for root, pattern in ((r, p) for r in roots or code_roots() for p in CODE_FILES):
        for path in root.rglob(pattern):
            if "__pycache__" in path.parts:
                continue
            try:
                stat = path.stat()
            except OSError:              # removed while we looked: the next look sees it
                continue
            parts.append(f"{root.name}/{path.relative_to(root)}:{stat.st_size}:"
                         f"{stat.st_mtime_ns}")
    return hashlib.sha1("\n".join(sorted(parts)).encode(),
                        usedforsecurity=False).hexdigest()[:16]


class CodeWatch:
    """Is the code on disk still the code this server started with? It looks again at most
    every `every` seconds, so a page asking every two seconds costs one look in a few."""

    def __init__(self, stamp: Callable[[], str] = code_stamp,
                 clock: Callable[[], float] = time.monotonic,
                 every: float = CODE_CHECK_SECONDS) -> None:
        self._stamp, self._clock, self._every = stamp, clock, every
        self.started_with = stamp()
        self._seen, self._looked = self.started_with, clock()
        self._lock = threading.Lock()
        self.told = False                # the terminal was told once

    def newer(self) -> bool:
        with self._lock:
            now = self._clock()
            if now - self._looked >= self._every:
                self._seen, self._looked = self._stamp(), now
            return self._seen != self.started_with


@lru_cache(maxsize=512)
def _thumbnail(path: str, mtime_ns: int) -> bytes | None:
    """A small copy made in memory, for runs that have no saved thumbnails."""
    return shrink_to_jpeg(Path(path).read_bytes(), THUMB_SIDE)


class DashboardHandler(BaseHTTPRequestHandler):
    """Answers the dashboard's requests. Read-only: it only ever handles GET."""

    workspace: Workspace                    # set by `make_handler`
    modules: Sequence[dict[str, Any]] = ()  # the modules there are to pick from
    walks: Mapping[str, str] = {}           # what each walk is, in a sentence, by its name
    judged_on: JudgedOn | None = None       # marks the walk each result was judged on
    code: CodeWatch | None = None           # whether journey changed on disk since the start

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if not self._asked_locally():
            self._send(HTTPStatus.FORBIDDEN, b"this dashboard answers on 127.0.0.1 only",
                       "text/plain")
            return
        try:
            if url.path == "/":
                self._send(HTTPStatus.OK, build_page().encode(), "text/html; charset=utf-8")
            elif url.path == "/api/apps":
                self._json(list_apps(self.workspace))
            elif url.path == "/api/notes":
                self._json(read_notes(self.workspace.home / NOTES))
            elif url.path == "/api/state":
                self._state(parse_qs(url.query))
            elif (shot := _SHOT.match(url.path)) is not None:
                kind, app_id, platform, walk, run_id, number, look, _ = shot.groups()
                self._shot(kind == THUMBS, app_id, platform, run_id, int(number), walk or "",
                           look or "")
            else:
                self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        except (JourneyError, ValueError) as err:
            self._send(HTTPStatus.BAD_REQUEST, str(err).encode(), "text/plain; charset=utf-8")
        except Exception as err:
            # anything else (often code that changed on disk under this server) is said in
            # words: a dropped connection looks to the page like a server that is gone
            log.exception("dashboard: %s failed", url.path)
            self._failed(f"The dashboard server could not answer ({type(err).__name__}: {err}).")

    def _newer(self) -> bool:
        """Is journey's code on disk newer than the code running here?"""
        if self.code is None or not self.code.newer():
            return False
        if not self.code.told:
            self.code.told = True
            print(UPDATED, flush=True)
        return True

    def _failed(self, message: str) -> None:
        newer = self._newer()
        if newer:
            message += " " + UPDATED
        with contextlib.suppress(OSError):  # the page went away, or the answer was half sent
            self._send(HTTPStatus.INTERNAL_SERVER_ERROR, message.encode(),
                       "text/plain; charset=utf-8", newer=newer)

    def _asked_locally(self) -> bool:
        try:
            name = urlsplit("//" + self.headers.get("Host", "")).hostname or ""
        except ValueError:
            return False
        return name in LOCAL_NAMES

    def _state(self, query: dict[str, list[str]]) -> None:
        app = find_app(query.get("app", [""])[0], self.workspace.catalog)
        platform = Platform(query.get("platform", ["android"])[0])
        run_id = query.get("run", [""])[0]
        newer = self._newer()
        tag = f'"{state_token(self.workspace, app, platform, run_id)}{"-newer" if newer else ""}"'
        if self.headers.get("If-None-Match") == tag:
            self._send(HTTPStatus.NOT_MODIFIED, b"", "application/json", tag=tag, newer=newer)
            return
        try:
            picture = app_state(self.workspace, app, platform, run_id, self.modules,
                                self.walks, self.judged_on)
        except (JourneyError, ValueError, KeyError, TypeError, OSError) as err:
            # a saved file that is damaged or was edited by hand: say which app and why
            where = self.workspace.app(app, platform).root
            self._failed(f"A saved file of {app.name} could not be read "
                         f"({type(err).__name__}: {err}). Look in {where}")
            return
        self._json({**picture, "code": {"newer": newer}}, tag=tag, newer=newer)

    def _shot(self, small: bool, app_id: str, platform: str, run_id: str,
              number: int, walk: str = "", look: str = "") -> None:
        space = self.workspace.app(find_app(app_id, self.workspace.catalog), Platform(platform))
        run = (space.walk(walk) if walk else space).run(run_id)
        name = f"{number:04d}" + (f".{look}" if look else "")
        home = self.workspace.home.resolve()
        full = (run.shots / f"{name}.png").resolve()
        if not full.is_relative_to(home) or not full.is_file():
            self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
            return
        if small:
            saved = (run.thumbs / f"{name}.jpg").resolve()   # a link out is not a thumbnail
            inside = saved.is_relative_to(home) and saved.is_file()
            body = saved.read_bytes() if inside else _thumbnail(
                str(full), full.stat().st_mtime_ns)
            if body is not None:
                self._send(HTTPStatus.OK, body, "image/jpeg", cache=True)
                return
        self._send(HTTPStatus.OK, full.read_bytes(), "image/png", cache=True)

    def _json(self, data: Any, tag: str = "", newer: bool = False) -> None:
        self._send(HTTPStatus.OK, json.dumps(data, ensure_ascii=False).encode(),
                   "application/json", tag=tag, newer=newer)

    def _send(self, status: HTTPStatus, body: bytes, kind: str, cache: bool = False,
              tag: str = "", newer: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if tag:
            self.send_header("ETag", tag)
        if newer:                        # the page asks for a restart, whatever the answer
            self.send_header("X-Journey-Code", "newer")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        log.debug("dashboard: " + format, *args)


def read_notes(folder: Path) -> list[dict[str, str]]:
    """Your notes: the markdown files right in `folder`, by name. A link, a file too big
    to be a note, or one that cannot be read as text is left out. The title is the first
    heading, else the file's name."""
    if not folder.is_dir() or folder.is_symlink():
        return []
    notes = []
    for path in sorted(folder.glob("*.md")):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > NOTE_BYTES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        title = next((line[2:].strip() for line in text.splitlines()
                      if line.startswith("# ")), "") or path.stem.replace("-", " ")
        notes.append({"name": path.stem, "title": title[:40], "text": text})
    return notes


def make_handler(ws: Workspace, catalogue: Sequence[dict[str, Any]] = (),
                 walks_about: Mapping[str, str] | None = None,
                 judged_on: JudgedOn | None = None,
                 code_watch: CodeWatch | None = None) -> type[BaseHTTPRequestHandler]:
    """The handler class for one workspace (the server makes one object per request).
    `catalogue`: the modules there are, described for a person choosing. `walks_about`:
    what each walk is, in a sentence. `judged_on`: marks which walk each module result was
    judged on, and which are out of date. `code_watch`: tells whether journey's code on
    disk changed since the server started (None: not watched)."""
    class Handler(DashboardHandler):
        workspace = ws
        modules = catalogue
        walks = walks_about or {}
        code = code_watch

    if judged_on is not None:            # a plain function on a class would be a method
        Handler.judged_on = staticmethod(judged_on)

    return Handler


def serve(ws: Workspace, port: int = 8787, catalogue: Sequence[dict[str, Any]] = (),
          walks_about: Mapping[str, str] | None = None,
          judged_on: JudgedOn | None = None) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port),
                                 make_handler(ws, catalogue, walks_about, judged_on, CodeWatch()))
    print(f"journey dashboard: http://127.0.0.1:{port}  (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
