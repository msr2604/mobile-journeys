"""The live dashboard: a small local web server over the workspace. Read-only.

    /                         the dashboard page
    /api/apps                 the catalog and which apps have data
    /api/state?app=&platform=&run=   one app's live picture (journey.live.state)
    /files/<app>/<platform>/runs/<run>/shots/<n>.png    a screenshot, full size
    /thumbs/<app>/<platform>/runs/<run>/shots/<n>.jpg   the same, small
    /files/<app>/<platform>/walks/<walk>/runs/...      the same, from a walk made for modules
    /files/.../shots/<n>.dark.png                      the same screen as the walk kept it
                                                       another way (dark, large-text...)

It binds to 127.0.0.1 only, answers only when it is asked for by a local name (so a web
page elsewhere cannot reach it through a host name that points here), serves nothing but
screenshots from inside the workspace, and never writes.

The page asks for the state every couple of seconds. The answer carries an `ETag`, a
fingerprint of the files behind it; when the page sends that tag back and nothing changed,
the answer is an empty "304 Not Modified" and the picture is not even rebuilt.
"""

import json
import logging
import re
from collections.abc import Mapping, Sequence
from functools import lru_cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from journey.catalog import Platform, find_app
from journey.errors import JourneyError
from journey.imaging import shrink_to_jpeg
from journey.live.page import build_page
from journey.live.state import JudgedOn, app_state, list_apps, state_token
from journey.workspace import Workspace

log = logging.getLogger(__name__)

LOCAL_NAMES = ("127.0.0.1", "localhost", "::1")
_SHOT = re.compile(r"^/(files|thumbs)/([\w-]+)/(android|ios)/(?:walks/([\w-]+)/)?runs/"
                   r"([\w-]+)/shots/(\d{1,6})(?:\.([a-z][\w-]{0,40}))?\.(png|jpg)$")
THUMB_SIDE = 520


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
            elif url.path == "/api/state":
                self._state(parse_qs(url.query))
            elif (shot := _SHOT.match(url.path)) is not None:
                kind, app_id, platform, walk, run_id, number, look, _ = shot.groups()
                self._shot(kind == "thumbs", app_id, platform, run_id, int(number), walk or "",
                           look or "")
            else:
                self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        except (JourneyError, ValueError) as err:
            self._send(HTTPStatus.BAD_REQUEST, str(err).encode(), "text/plain; charset=utf-8")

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
        tag = f'"{state_token(self.workspace, app, platform, run_id)}"'
        if self.headers.get("If-None-Match") == tag:
            self._send(HTTPStatus.NOT_MODIFIED, b"", "application/json", tag=tag)
            return
        try:
            picture = app_state(self.workspace, app, platform, run_id, self.modules,
                                self.walks, self.judged_on)
        except (ValueError, KeyError, TypeError, OSError) as err:
            # a saved file that is damaged or was edited by hand: say which app and why
            where = self.workspace.app(app, platform).root
            message = (f"A saved file of {app.name} could not be read "
                       f"({type(err).__name__}: {err}). Look in {where}")
            self._send(HTTPStatus.INTERNAL_SERVER_ERROR, message.encode(),
                       "text/plain; charset=utf-8")
            return
        self._json(picture, tag=tag)

    def _shot(self, small: bool, app_id: str, platform: str, run_id: str,
              number: int, walk: str = "", look: str = "") -> None:
        space = self.workspace.app(find_app(app_id, self.workspace.catalog), Platform(platform))
        run = (space.walk(walk) if walk else space).run(run_id)
        name = f"{number:04d}" + (f".{look}" if look else "")
        full = (run.shots / f"{name}.png").resolve()
        if not full.is_relative_to(self.workspace.home.resolve()) or not full.is_file():
            self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
            return
        if small:
            saved = run.root / "thumbs" / f"{name}.jpg"
            body = saved.read_bytes() if saved.is_file() else _thumbnail(
                str(full), full.stat().st_mtime_ns)
            if body is not None:
                self._send(HTTPStatus.OK, body, "image/jpeg", cache=True)
                return
        self._send(HTTPStatus.OK, full.read_bytes(), "image/png", cache=True)

    def _json(self, data: Any, tag: str = "") -> None:
        self._send(HTTPStatus.OK, json.dumps(data, ensure_ascii=False).encode(),
                   "application/json", tag=tag)

    def _send(self, status: HTTPStatus, body: bytes, kind: str, cache: bool = False,
              tag: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if tag:
            self.send_header("ETag", tag)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        log.debug("dashboard: " + format, *args)


def make_handler(ws: Workspace, catalogue: Sequence[dict[str, Any]] = (),
                 walks_about: Mapping[str, str] | None = None,
                 judged_on: JudgedOn | None = None) -> type[BaseHTTPRequestHandler]:
    """The handler class for one workspace (the server makes one object per request).
    `catalogue`: the modules there are, described for a person choosing. `walks_about`:
    what each walk is, in a sentence. `judged_on`: marks which walk each module result was
    judged on, and which are out of date."""
    class Handler(DashboardHandler):
        workspace = ws
        modules = catalogue
        walks = walks_about or {}

    if judged_on is not None:            # a plain function on a class would be a method
        Handler.judged_on = staticmethod(judged_on)

    return Handler


def serve(ws: Workspace, port: int = 8787, catalogue: Sequence[dict[str, Any]] = (),
          walks_about: Mapping[str, str] | None = None,
          judged_on: JudgedOn | None = None) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port),
                                 make_handler(ws, catalogue, walks_about, judged_on))
    print(f"journey dashboard: http://127.0.0.1:{port}  (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
