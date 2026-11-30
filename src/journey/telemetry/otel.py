"""Events as OpenTelemetry (OTLP/HTTP, JSON encoding), and the one place that sends them.

Each event becomes a log record; a few numbers also become metrics (how many commands, a
walk's moves, cost and time). They go to the address the person set in
JOURNEY_OTEL_ENDPOINT, with the headers in JOURNEY_OTEL_HEADERS, and nowhere else:
journey has no address of its own. `payloads` builds what is sent, and `journey share
--preview` prints what the same function builds, so what is shown is what would go.

A failed send never fails the command: it waits at most TIMEOUT seconds, says so once in
the log, and the event stays in the workspace's own record.
"""

import json
import logging
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from journey.telemetry.schema import level_of

log = logging.getLogger(__name__)
TIMEOUT = 3.0
SCOPE = {"name": "journey.telemetry", "version": "1"}
LOGS, METRICS = "v1/logs", "v1/metrics"
INFO, WARN, ERROR = (9, "INFO"), (13, "WARN"), (17, "ERROR")
DELTA = 1                            # AGGREGATION_TEMPORALITY_DELTA
# post(url, body, headers, timeout) -> HTTP status. Tests hand in their own.
Post = Callable[[str, bytes, dict[str, str], float], int]
_warned: list[bool] = []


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


def _points(events: Iterable[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        body, at = event["body"], nanos(str(event.get("at", "")))

        def point(name: str, number: float | int, attrs: Mapping[str, Any],
                  body: Mapping[str, Any] = body, at: str = at) -> None:
            amount = {"asInt": str(number)} if isinstance(number, int) else {
                "asDouble": float(number)}
            found.setdefault(name, []).append(
                {"timeUnixNano": at, "attributes": attributes(attrs), **amount})

        if event["kind"] == "command":
            point("journey.commands", 1, {"command": body.get("command"),
                                          "exit_code": body.get("exit_code"),
                                          "duration": body.get("duration")})
        elif event["kind"] == "run_summary":
            attrs = {k: body.get(k) for k in ("app", "platform", "toolkit", "ended")}
            point("journey.run.moves", int(body.get("moves", 0)), attrs)
            point("journey.run.cost", float(body.get("cost_usd", 0.0)), attrs)
            point("journey.run.duration", float(body.get("seconds", 0.0)), attrs)
    return found


UNITS = {"journey.commands": "{command}", "journey.run.moves": "{move}",
         "journey.run.cost": "USD", "journey.run.duration": "s"}


def payloads(events: Iterable[Mapping[str, Any]], level: int, version: str
             ) -> list[tuple[str, dict[str, Any]]]:
    """What is sent for `events` at consent `level` (1 or 2): (path, OTLP JSON) pairs.
    Events of a kind above the level are left out; at level 0 nothing is sent."""
    chosen = [e for e in events if level_of(str(e.get("kind"))) <= level]
    if not chosen:
        return []
    install = str(chosen[-1].get("install", ""))
    where = resource(version, install)
    out: list[tuple[str, dict[str, Any]]] = [(LOGS, {"resourceLogs": [{
        "resource": where, "scopeLogs": [{
            "scope": SCOPE, "logRecords": [log_record(e) for e in chosen]}]}]})]
    metrics = [{"name": name, "unit": UNITS[name], "sum": {
        "aggregationTemporality": DELTA, "isMonotonic": True, "dataPoints": points}}
        for name, points in _points(chosen).items()]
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
    signal's path ("v1/logs") after it."""
    return endpoint.rstrip("/").removesuffix(f"/{LOGS}").removesuffix(f"/{METRICS}") \
        + f"/{path}"


def _post(url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
    # send() lets only http:// and https:// addresses through
    request = urllib.request.Request(url, data=body, headers=headers,  # noqa: S310
                                     method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310
        return int(reply.status)


def send(endpoint: str, headers: str, sent: list[tuple[str, dict[str, Any]]],
         post: Post | None = None, timeout: float = TIMEOUT) -> bool:
    """Send each payload to `endpoint`. True when all were taken. Any failure is logged
    once per process and never raised."""
    if not endpoint.startswith(("http://", "https://")) or not sent:
        return False
    post = post or _post
    head = {"Content-Type": "application/json", **parse_headers(headers)}
    try:
        for path, payload in sent:
            status = post(url_for(endpoint, path), json.dumps(payload).encode(), head,
                          timeout)
            if not 200 <= status < 300:
                raise OSError(f"the endpoint answered HTTP {status}")
    except Exception as err:             # whatever it was, the command goes on
        if not _warned:
            _warned.append(True)
            log.warning("telemetry: could not send to %s (%s); kept in the workspace only",
                        host_of(endpoint), type(err).__name__)
        return False
    return True
