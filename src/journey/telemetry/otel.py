"""Events as OpenTelemetry (OTLP/HTTP, JSON encoding), and the one place that sends them.

Each event becomes a log record; a few numbers also become metrics: how many commands (a
cumulative counter, totalled over the local record) and a walk's moves, cost and time
(gauges). They go to the address the person set in
JOURNEY_OTEL_ENDPOINT, with the headers in JOURNEY_OTEL_HEADERS, and nowhere else:
journey has no address of its own. `payloads` builds what is sent, and `journey share
--preview` prints what the same function builds, so what is shown is what would go.

A failed send never fails the command: a send waits at most TIMEOUT seconds in all, says
once in the log which part went and which did not, and the event stays in the workspace's
own record. After one failed send, nothing more is sent by that process, so a dead address
costs a command at most TIMEOUT seconds. A redirect is refused: the headers (a vendor's
key) never go to another address.
"""

import json
import logging
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from journey.telemetry.local import number
from journey.telemetry.schema import level_of

log = logging.getLogger(__name__)
TIMEOUT = 3.0
SCOPE = {"name": "journey.telemetry", "version": "1"}
LOGS, METRICS = "v1/logs", "v1/metrics"
INFO, WARN, ERROR = (9, "INFO"), (13, "WARN"), (17, "ERROR")
CUMULATIVE = 2                       # AGGREGATION_TEMPORALITY_CUMULATIVE
# post(url, body, headers, timeout) -> HTTP status. Tests hand in their own.
Post = Callable[[str, bytes, dict[str, str], float], int]
_warned: list[bool] = []          # a failed send was logged: nothing more is tried
_said_http: list[bool] = []
LOOPBACK = ("127.0.0.1", "localhost", "::1")


def value(v: Any) -> dict[str, Any]:
    """A Python value as an OTLP AnyValue."""
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, int):
        return {"intValue": str(v)}                  # 64-bit integers are strings in JSON
    if isinstance(v, float):
        return {"doubleValue": v}
    if isinstance(v, Mapping):
        return {"kvlistValue": {"values": attributes(v)}}
    if isinstance(v, list | tuple):
        return {"arrayValue": {"values": [value(x) for x in v]}}
    return {"stringValue": "" if v is None else str(v)}


def attributes(data: Mapping[str, Any], prefix: str = "") -> list[dict[str, Any]]:
    return [{"key": f"{prefix}{k}", "value": value(v)} for k, v in data.items()
            if v is not None]


def nanos(at: str) -> str:
    try:
        moment = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return "0"
    return str(int(moment.timestamp()) * 1_000_000_000)


def resource(version: str, install: str) -> dict[str, Any]:
    return {"attributes": attributes({
        "service.name": "journey", "service.version": version,
        "service.instance.id": install, "os.type": sys.platform,
        "process.runtime.name": sys.implementation.name,
        "process.runtime.version": "{}.{}".format(*sys.version_info[:2])})}


def _severity(event: Mapping[str, Any]) -> tuple[int, str]:
    if event["kind"] == "error":
        return ERROR
    if event["kind"] == "command" and event["body"].get("exit_code"):
        return WARN
    return INFO


def log_record(event: Mapping[str, Any]) -> dict[str, Any]:
    number, text = _severity(event)
    at = nanos(str(event.get("at", "")))
    return {"timeUnixNano": at, "observedTimeUnixNano": at, "severityNumber": number,
            "severityText": text, "eventName": f"journey.{event['kind']}",
            "body": {"stringValue": f"journey.{event['kind']}"},
            "attributes": attributes({"event.name": f"journey.{event['kind']}",
                                      "journey.schema": event.get("schema"),
                                      "journey.event.version": event.get("version")})
            + attributes(event["body"], "journey.")}


def _nanos(at: Any) -> int:
    return int(nanos(str(at or "")))


def _metrics(history: list[Mapping[str, Any]], first: int, level: int
             ) -> list[dict[str, Any]]:
    """The metrics for history[first:], walked from the start of the local record.

    `journey.commands` is a cumulative counter: its value is the running total of commands
    (by name and exit code) in the whole local record up to that event, from the time the
    record began, so it only grows and every backend can read it. A walk's moves, cost
    and time are gauges: one reading per walk. Each series sends only its latest point,
    and a point's time is its event's second plus the event's place in the record (in
    nanoseconds), so two events in the same second never share a timestamp."""
    if not history:
        return []
    start = _nanos(history[0].get("at"))
    totals: dict[tuple[Any, ...], int] = {}
    found: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}

    def point(name: str, kind: str, number: float | int, attrs: Mapping[str, Any],
              at: int) -> None:
        amount = {"asInt": str(number)} if isinstance(number, int) else {
            "asDouble": float(number)}
        data = {"timeUnixNano": str(at), "attributes": attributes(attrs), **amount}
        if kind == "sum":
            data = {"startTimeUnixNano": str(start), **data}
        found[(name, json.dumps(attrs, sort_keys=True, default=str))] = (kind, data)

    for place, event in enumerate(history):
        body, kind = event["body"], event.get("kind")
        at = max(_nanos(event.get("at")), start) + place + 1
        if kind == "command":
            attrs = {"command": body.get("command"), "exit_code": body.get("exit_code")}
            series = tuple(attrs.values())
            totals[series] = totals.get(series, 0) + 1
            if place >= first and level_of("command") <= level:
                point("journey.commands", "sum", totals[series], attrs, at)
        elif kind == "run_summary" and place >= first and level_of(kind) <= level:
            attrs = {k: body.get(k) for k in ("app", "platform", "toolkit", "ended")}
            point("journey.run.moves", "gauge", int(number(body.get("moves"))), attrs, at)
            point("journey.run.cost", "gauge", number(body.get("cost_usd")), attrs, at)
            point("journey.run.duration", "gauge", number(body.get("seconds")), attrs, at)
    metrics: dict[str, dict[str, Any]] = {}
    for (name, _), (kind, data) in found.items():
        metric = metrics.setdefault(name, {"name": name, "unit": UNITS[name], kind: (
            {"aggregationTemporality": CUMULATIVE, "isMonotonic": True, "dataPoints": []}
            if kind == "sum" else {"dataPoints": []})})
        metric[kind]["dataPoints"].append(data)
    return list(metrics.values())


UNITS = {"journey.commands": "{command}", "journey.run.moves": "{move}",
         "journey.run.cost": "USD", "journey.run.duration": "s"}


def payloads(history: Iterable[Mapping[str, Any]], level: int, version: str,
             last: int = 0) -> list[tuple[str, dict[str, Any]]]:
    """What is sent for the last `last` events of `history` (all of them when 0) at
    consent `level` (1 or 2): (path, OTLP JSON) pairs. `history` is the local record,
    oldest first; the counters' totals are counted over all of it. Events of a kind above
    the level are left out; at level 0 nothing is sent."""
    every = list(history)
    first = max(0, len(every) - last) if last else 0
    chosen = [e for e in every[first:] if level_of(str(e.get("kind"))) <= level]
    if not chosen:
        return []
    install = str(chosen[-1].get("install", ""))
    where = resource(version, install)
    out: list[tuple[str, dict[str, Any]]] = [(LOGS, {"resourceLogs": [{
        "resource": where, "scopeLogs": [{
            "scope": SCOPE, "logRecords": [log_record(e) for e in chosen]}]}]})]
    metrics = _metrics(every, first, level)
    if metrics:
        out.append((METRICS, {"resourceMetrics": [{
            "resource": where, "scopeMetrics": [{"scope": SCOPE, "metrics": metrics}]}]}))
    return out


def parse_headers(text: str) -> dict[str, str]:
    """`key=value,key2=value2`, as OpenTelemetry's own OTEL_EXPORTER_OTLP_HEADERS is
    written (values may be percent-encoded)."""
    found = {}
    for part in text.split(","):
        key, sep, val = part.partition("=")
        if sep and key.strip():
            found[urllib.parse.unquote(key.strip())] = urllib.parse.unquote(val.strip())
    return found


def host_of(endpoint: str) -> str:
    """The endpoint's host (and port), never its path, query or any user in it."""
    try:
        parts = urllib.parse.urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return "an address that cannot be read"
    host = parts.hostname or ""
    return f"{host}:{port}" if host and port else host


def url_for(endpoint: str, path: str) -> str:
    """The OTLP base address the person set (host and port, maybe a path) with the
    signal's path ("v1/logs") after it, before any query (`?token=...`)."""
    parts = urllib.parse.urlsplit(endpoint)
    base = parts.path.rstrip("/").removesuffix(f"/{LOGS}").removesuffix(f"/{METRICS}")
    return urllib.parse.urlunsplit(parts._replace(path=f"{base}/{path}"))


# Where Linux and macOS keep the system's certificate authorities. Python from python.org
# on macOS has none of its own until "Install Certificates.command" is run.
CA_BUNDLES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt",
              "/etc/pki/tls/certs/ca-bundle.crt")
CERT_HELP = ("the server's certificate could not be checked: set SSL_CERT_FILE to a CA "
             "bundle, or run Python's \"Install Certificates.command\"")
_contexts: list[ssl.SSLContext] = []


class Refused(OSError):
    """The endpoint answered, with a status other than 2xx."""

    def __init__(self, status: int, detail: str = "") -> None:
        super().__init__(f"HTTP {status}" + (f" {detail}" if detail else ""))
        self.status, self.detail = status, detail


def tls_context(bundles: Iterable[str] = CA_BUNDLES) -> ssl.SSLContext:
    """Python's default context, which always checks certificates. When it has no
    certificate authorities loaded (and SSL_CERT_FILE/SSL_CERT_DIR are not set), the
    first system bundle found is loaded into it. Checking is never turned off."""
    context = ssl.create_default_context()
    if context.get_ca_certs() or os.environ.get("SSL_CERT_FILE") \
            or os.environ.get("SSL_CERT_DIR"):
        return context
    for path in bundles:
        if os.path.isfile(path):
            try:
                context.load_verify_locations(cafile=path)
            except (OSError, ssl.SSLError):
                continue
            return context
    return context


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx is an answer, not an address to follow: following it would hand the headers
    to another host and count the send as taken."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _detail(raw: bytes) -> str:
    """The first line of an error reply, short."""
    text = raw.decode("utf-8", "replace").strip()
    return " ".join(text.splitlines()[:1])[:200]


def _post(url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
    # send() lets only http:// and https:// addresses through
    request = urllib.request.Request(url, data=body, headers=headers,  # noqa: S310
                                     method="POST")
    context = None
    if url.startswith("https://"):
        if not _contexts:
            _contexts.append(tls_context())
        context = _contexts[0]
    handlers: list[urllib.request.BaseHandler] = [
        _NoRedirect(), urllib.request.HTTPSHandler(context=context)]
    if urllib.parse.urlsplit(url).hostname in LOOPBACK:
        # a collector on this machine is reached directly, never through the system
        # proxy (which would see the headers)
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(request, timeout=timeout) as reply:
            return int(reply.status)
    except urllib.error.HTTPError as err:
        try:
            detail = _detail(err.read())
        except OSError:
            detail = ""
        raise Refused(err.code, detail) from None


WAIT_TURN = 0.1                      # seconds: how long one wait for a send's thread is


def _within(seconds: float, post: Post, *args: Any) -> int:
    """`post(*args)`, given at most `seconds` in all: a socket timeout bounds each read,
    not a reply that comes a byte at a time. Past the time it is left to end on its own
    (a daemon thread) and TimeoutError is raised."""
    box: list[int | BaseException] = []

    def run() -> None:
        try:
            box.append(post(*args))
        except BaseException as err:
            box.append(err)

    thread = threading.Thread(target=run, name="telemetry-send", daemon=True)
    thread.start()
    ends = time.monotonic() + seconds
    # waited for in short turns, so Ctrl-C is heard at once and not after the whole time
    while thread.is_alive() and (left := ends - time.monotonic()) > 0:
        thread.join(min(left, WAIT_TURN))
    if not box:
        raise TimeoutError
    if isinstance(box[0], BaseException):
        raise box[0]
    return box[0]


def _why(err: Exception) -> str:
    if isinstance(err, Refused):
        return f"refused: {err}"
    reason = getattr(err, "reason", err)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return f"not sent: {CERT_HELP}"
    return f"not sent: {type(err).__name__}"


def send(endpoint: str, headers: str, sent: list[tuple[str, dict[str, Any]]],
         post: Post | None = None, timeout: float = TIMEOUT) -> bool:
    """Send each payload to `endpoint`, within `timeout` seconds in all. True when all were
    taken. Any failure is logged once per process, saying which part went and which did
    not, and never raised (Ctrl-C during a send included: the send is given up); after
    it this process sends nothing more."""
    if not endpoint.startswith(("http://", "https://")) or not sent or _warned:
        return False
    post = post or _post
    head = {"Content-Type": "application/json", **parse_headers(headers)}
    if endpoint.startswith("http://") and headers.strip() and not _said_http \
            and urllib.parse.urlsplit(endpoint).hostname not in LOOPBACK:
        _said_http.append(True)
        log.warning("telemetry: %s is plain http: JOURNEY_OTEL_HEADERS cross the network "
                    "unencrypted; use https", host_of(endpoint))
    said: list[str] = []
    taken = True
    ends = time.monotonic() + timeout
    for path, payload in sent:
        part = "logs" if path == LOGS else "metrics"
        left = ends - time.monotonic()
        try:
            if left <= 0:
                raise TimeoutError
            status = _within(left, post, url_for(endpoint, path),
                             json.dumps(payload).encode(), head, left)
            if not 200 <= status < 300:
                raise Refused(status)
            said.append(f"{part} sent")
        except KeyboardInterrupt:        # Ctrl-C while sending: given up at once, and the
            taken = False                # command still ends with its own result
            said.append(f"{part} not sent: interrupted")
            break
        except Exception as err:         # whatever it was, the command goes on
            taken = False
            said.append(f"{part} {_why(err)}")
            if not isinstance(err, Refused):
                break                    # it could not be reached: do not wait again
    if not taken and not _warned:
        _warned.append(True)
        log.warning("telemetry: to %s, %s; kept in the workspace only",
                    host_of(endpoint), "; ".join(said))
    return taken
