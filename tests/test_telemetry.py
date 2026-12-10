"""What journey records of its own use: only allowed fields, nothing sent unless the person
set it up, the preview is what would be sent, and a failed send never breaks a command.

No test here reaches the network: the sender is handed a fake, or a server on 127.0.0.1.
"""

import _thread
import fcntl
import json
import os
import random
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import fields
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest
from journey_core.errors import ConfigError
from journey_core.workspace import Workspace

from journey import __version__, cli, pipeline, telemetry
from journey.catalog import Platform, find_app
from journey.config import Settings, load_settings
from journey.doctor import telemetry_check
from journey.telemetry import Consent, otel, redact, schema

AT = "2026-11-30T10:00:00Z"


class Posts:
    """A sender that keeps what it was given instead of sending it."""

    def __init__(self, status: int = 200) -> None:
        self.calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []
        self.status = status

    def __call__(self, url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
        assert timeout <= otel.TIMEOUT
        self.calls.append((url, json.loads(body), headers))
        return self.status


def every_key(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from every_key(inner)
    elif isinstance(value, list | tuple):
        for inner in value:
            yield from every_key(inner)


STEP_KEYS = ("seq", "at", "journey_id", "screen", "showing", "thinking", "action", "outcome",
             "done", "shot", "signature", "thumb", "prev_worked", "prev_note", "tree", "target",
             "text", "settled", "look_s", "act_s", "tokens_in", "tokens_out", "cost_usd", "kind",
             "reads", "variants", "screen_kind", "png", "screenshot", "name", "goal", "url")


def a_step(rng: random.Random) -> dict[str, Any]:
    """A step dict with the step log's fields, the allowlists' fields and made-up ones, each
    holding a value of any type."""
    allowed = sorted({k for spec in redact.ALLOWED.values() for k in spec}
                     | {k for row in (redact.SIGNAL_ROW, redact.SOURCE_ROW) for k in row})
    pool = [*STEP_KEYS, *redact.FORBIDDEN, *allowed, *(f"x{rng.randrange(999)}" for _ in range(5))]
    values: list[Any] = ["Tap Sign in with jo@example.com", "/Users/jo/app", 7, 0.5, True, None,
                         ["a", 3], {"thinking": "secret", "screen": "Home"},
                         [{"id": "x", "count": 1, "total": 2, "examples": ["Jo's list"]}],
                         {"completed": 3, "shot": 9, "Bad Key!": 1}]
    return {k: rng.choice(values) for k in rng.sample(pool, rng.randrange(1, len(pool)))}


def test_no_forbidden_or_unknown_field_survives_redaction() -> None:
    rng = random.Random(7)  # noqa: S311 (made-up data, not secrets)
    for _ in range(400):
        step = a_step(rng)
        for kind, spec in redact.ALLOWED.items():
            body = redact.body(kind, step)
            assert set(body) <= set(spec), kind
            assert not set(every_key(body)) & redact.FORBIDDEN, (kind, body)
            text = json.dumps(body)
            assert "jo@example.com" not in text
            assert "/Users/jo" not in text
            assert "secret" not in text
    assert redact.body("no such kind", {"command": "apps"}) == {}


def test_values_of_the_wrong_type_are_dropped() -> None:
    body = redact.body("run_summary", {"moves": "12", "cost_usd": True, "app": 3,
                                       "journeys": {"completed": 2, "Not a key": 1,
                                                    "thinking": 1, "partial": "x"},
                                       "signals": [{"id": "guard_refusals", "count": 2,
                                                    "total": 9, "fact": "The guard..."}]})
    assert body == {"journeys": {"completed": 2},
                    "signals": [{"id": "guard_refusals", "count": 2, "total": 9}]}


def test_no_list_names_a_forbidden_field_and_every_kind_is_listed_in_full() -> None:
    """A field added to an event but not to its list would be dropped without a word; a
    forbidden field on a list would be sent."""
    for kind, spec in redact.ALLOWED.items():
        assert not set(every_key(dict(spec))) & redact.FORBIDDEN, kind
    for kind, made in schema.KINDS.items():
        assert {f.name for f in fields(made)} == set(redact.ALLOWED[kind]), kind


@pytest.mark.parametrize(("text", "gone"), [
    ("from jo.bloggs+x@mail.example.org", "bloggs"),
    ("in /Users/jo/projects", "/Users/jo"),
    ("in /home/jo/x", "/home/jo"),
    ("Authorization: Bearer abc.def.ghi", "abc.def"),
    ("key sk-ant-api03-AAAAAAAAAAAAAAAA", "AAAAAAAA"),
    ("api_key=hunter2", "hunter2"),
    ("card 4242 4242 4242 4242", "4242"),
    ("call +1 555-123-4567", "555"),
    ("x" * 300, "x" * 81),
])
def test_text_is_scrubbed(text: str, gone: str) -> None:
    assert gone not in redact.scrub(text)


def test_short_numbers_and_plain_words_stay() -> None:
    assert redact.scrub("explore-14 at 3.13, 12 moves") == "explore-14 at 3.13, 12 moves"


def test_a_built_in_app_is_named_and_any_other_is_hashed() -> None:
    assert redact.app_label("wikipedia", True, "abc") == "wikipedia"
    mine = redact.app_label("com.acme.secret", False, "abc")
    assert mine.startswith("app-")
    assert "acme" not in mine
    assert mine == redact.app_label("com.acme.secret", False, "abc")
    assert mine != redact.app_label("com.acme.secret", False, "another install")


def test_flags_are_kept_by_name_only() -> None:
    argv = ["build", "my-app", "--with=reader,colours:dark", "--journey", "j-1", "-v",
            "--snapshot", "/Users/jo/snap", "-5"]
    assert redact.flag_names(argv) == ("--with", "--journey", "-v", "--snapshot")


def workspace(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path / "ws")


def a_command() -> telemetry.Command:
    return telemetry.Command("apps", ("--json",), 0, "<1s", "3.13", "darwin")


def a_run() -> telemetry.RunSummary:
    return telemetry.RunSummary(command="run", app="wikipedia", platform="android",
                                toolkit="native", ended="done", moves=12, cost_usd=0.5,
                                seconds=300.0, signals=({"id": "guard_refusals", "count": 1,
                                                         "total": 12},))


def test_the_preview_is_exactly_what_the_sender_sends(tmp_path: Path) -> None:
    ws, posts = workspace(tmp_path), Posts()
    agreed = Consent("2", "https://otlp.example.com:4318", "api-key=k")
    shown = []
    for event in (a_command(), a_run(), a_command()):
        telemetry.record(ws, agreed, event, __version__, post=posts)
        shown += telemetry.preview(telemetry.local.read(ws), 2, __version__, last=1)
    sent = [(url, body) for url, body, _ in posts.calls]
    assert sent == [(f"https://otlp.example.com:4318/{path}", body) for path, body in shown]
    assert [url.rsplit("/", 2)[-2:] for url, _ in sent] == [["v1", "logs"], ["v1", "metrics"]] * 3
    assert all(headers["api-key"] == "k" for _, _, headers in posts.calls)


def test_the_share_preview_prints_the_payload_the_sender_builds(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "local")
    assert cli.main(["apps"]) == 0
    events = telemetry.local.read(Workspace(tmp_path / "ws"))
    capsys.readouterr()
    assert cli.main(["share", "--preview", "--level", "1"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed == [{"path": p, "body": b}
                       for p, b in otel.payloads(events, 1, __version__, last=10)]


@pytest.mark.parametrize(("level", "endpoint"), [
    ("off", "https://otlp.example.com"), ("local", "https://otlp.example.com"),
    ("1", ""), ("2", "")])
def test_nothing_is_sent_without_both_a_level_and_an_endpoint(
        tmp_path: Path, level: str, endpoint: str) -> None:
    posts = Posts()
    for event in (a_command(), a_run()):
        telemetry.record(workspace(tmp_path), Consent(level, endpoint), event, __version__,
                         post=posts)
    assert posts.calls == []


def test_level_1_sends_counters_and_never_a_run_summary(tmp_path: Path) -> None:
    posts = Posts()
    agreed = Consent("1", "https://otlp.example.com")
    telemetry.record(workspace(tmp_path), agreed, a_run(), __version__, post=posts)
    assert posts.calls == []
    telemetry.record(workspace(tmp_path), agreed, a_command(), __version__, post=posts)
    assert len(posts.calls) == 2
    assert "run_summary" not in json.dumps(posts.calls)


def test_off_writes_nothing_at_all(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "off")
    assert cli.main(["apps"]) == 0
    assert cli.main(["status", "no-such-app"]) == 2
    assert not (tmp_path / "ws" / "telemetry").exists()
    assert telemetry.record(workspace(tmp_path), Consent("off"), a_command(), "1") is None
    assert not (tmp_path / "ws").exists()


def test_local_keeps_command_events_with_flag_names_only(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "local")
    assert cli.main(["build", "com.acme.private", "--with", "reader", "--journey", "j9"]) == 2
    written = (tmp_path / "ws" / "telemetry" / "events.jsonl").read_text(encoding="utf-8")
    for secret in ("acme", "reader", "j9", str(tmp_path)):
        assert secret not in written
    events = telemetry.local.read(Workspace(tmp_path / "ws"))
    assert [e["kind"] for e in events] == ["command", "error"]
    assert events[0]["body"]["flags"] == ["--with", "--journey"]
    assert events[0]["body"]["exit_code"] == 2
    assert events[1]["body"]["type"] == "ConfigError"
    assert all(f.startswith("journey/") for f in events[1]["body"]["frames"])
    assert all(e["schema"] == telemetry.SCHEMA for e in events)


def test_a_crash_is_recorded_by_type_and_journeys_frames_and_still_raised(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "local")

    def broken(args: object) -> int:
        raise RuntimeError("at /Users/jo/secret")

    monkeypatch.setattr(cli, "_dispatch", broken)
    with pytest.raises(RuntimeError):
        cli.main(["apps"])
    written = (tmp_path / "ws" / "telemetry" / "events.jsonl").read_text(encoding="utf-8")
    assert "secret" not in written
    error = telemetry.local.read(Workspace(tmp_path / "ws"))[-1]
    assert error["body"]["type"] == "RuntimeError"
    assert error["body"]["frames"][-1] == "journey/cli.py:_guarded"


class Collector(BaseHTTPRequestHandler):
    """A stand-in OpenTelemetry collector on 127.0.0.1."""

    got: ClassVar[list[tuple[str, dict[str, str], dict[str, Any]]]] = []
    status = 200
    statuses: ClassVar[dict[str, int]] = {}
    reply = b""

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        Collector.got.append((self.path, {k.lower(): v for k, v in self.headers.items()},
                              json.loads(self.rfile.read(length))))
        status = Collector.statuses.get(self.path, Collector.status)
        reply = Collector.reply if status >= 300 else b""
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def collector() -> Iterator[str]:
    Collector.got, Collector.status, Collector.statuses, Collector.reply = [], 200, {}, b""
    server = HTTPServer(("127.0.0.1", 0), Collector)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_the_sender_posts_valid_otlp_json_to_a_collector(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, collector: str) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "1")
    monkeypatch.setenv("JOURNEY_OTEL_ENDPOINT", collector)
    monkeypatch.setenv("JOURNEY_OTEL_HEADERS", "api-key=abc%3D,x-team=mobile")
    assert cli.main(["apps"]) == 0
    paths = [path for path, _, _ in Collector.got]
    assert paths == ["/v1/logs", "/v1/metrics"]
    _, headers, logs = Collector.got[0]
    assert headers["content-type"] == "application/json"
    assert headers["api-key"] == "abc="
    assert headers["x-team"] == "mobile"
    resource = logs["resourceLogs"][0]["resource"]["attributes"]
    named = {a["key"]: a["value"] for a in resource}
    assert named["service.name"] == {"stringValue": "journey"}
    assert named["service.version"] == {"stringValue": __version__}
    record = logs["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
    assert int(record["timeUnixNano"]) > 0
    assert record["severityNumber"] == 9
    attrs = {a["key"]: a["value"] for a in record["attributes"]}
    assert attrs["journey.command"] == {"stringValue": "apps"}
    assert attrs["journey.exit_code"] == {"intValue": "0"}
    for attr in record["attributes"]:
        assert set(attr) == {"key", "value"}
        assert len(attr["value"]) == 1
    metric = Collector.got[1][2]["resourceMetrics"][0]["scopeMetrics"][0]["metrics"][0]
    assert metric["name"] == "journey.commands"
    assert metric["sum"]["dataPoints"][0]["asInt"] == "1"
    assert metric["sum"]["aggregationTemporality"] == 2


def metrics_of(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    found = body["resourceMetrics"][0]["scopeMetrics"][0]["metrics"]
    return {m["name"]: m for m in found}


def test_commands_are_a_cumulative_counter_that_only_grows(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, collector: str) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "1")
    monkeypatch.setenv("JOURNEY_OTEL_ENDPOINT", collector)       # plain http on 127.0.0.1
    assert cli.main(["apps"]) == 0
    assert cli.main(["apps"]) == 0
    sums = [metrics_of(body)["journey.commands"]["sum"]
            for path, _, body in Collector.got if path == "/v1/metrics"]
    assert len(sums) == 2
    assert all(s["aggregationTemporality"] == 2 and s["isMonotonic"] for s in sums)
    points = [s["dataPoints"][0] for s in sums]
    assert [p["asInt"] for p in points] == ["1", "2"]
    assert points[0]["startTimeUnixNano"] == points[1]["startTimeUnixNano"]
    assert int(points[0]["startTimeUnixNano"]) > 0
    assert int(points[0]["startTimeUnixNano"]) < int(points[0]["timeUnixNano"]) \
        < int(points[1]["timeUnixNano"])
    assert "duration" not in json.dumps(points)              # few series: name and exit


def test_a_walks_numbers_are_gauges(tmp_path: Path) -> None:
    posts = Posts()
    agreed = Consent("2", "https://otlp.example.com")
    for _ in range(2):
        telemetry.record(workspace(tmp_path), agreed, a_run(), __version__, post=posts)
    for _, body, _ in posts.calls:
        if "resourceMetrics" not in body:
            continue
        found = metrics_of(body)
        assert set(found) == {"journey.run.moves", "journey.run.cost", "journey.run.duration"}
        for metric in found.values():
            assert "sum" not in metric
            assert len(metric["gauge"]["dataPoints"]) == 1
        assert found["journey.run.moves"]["gauge"]["dataPoints"][0]["asInt"] == "12"
        assert found["journey.run.cost"]["gauge"]["dataPoints"][0]["asDouble"] == 0.5


def test_tls_loads_a_system_bundle_when_python_has_none(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setattr(otel.ssl, "create_default_context",
                        lambda: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    bundle = Path(__file__).parent / "data" / "telemetry" / "test-ca.pem"
    context = otel.tls_context((str(tmp_path / "missing.pem"), str(bundle)))
    assert len(context.get_ca_certs()) == 1
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    bare = otel.tls_context((str(tmp_path / "missing.pem"),))
    assert bare.get_ca_certs() == []
    assert bare.verify_mode == ssl.CERT_REQUIRED
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "mine.pem"))   # the person's own wins
    assert otel.tls_context((str(bundle),)).get_ca_certs() == []


def test_a_certificate_that_cannot_be_checked_says_how_to_fix_it(
        monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(otel, "_warned", [])

    def unchecked(*args: object) -> int:
        raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "unable to get issuer"))

    with caplog.at_level("WARNING"):
        assert not otel.send("https://otlp.example.com", "", [("v1/logs", {}),
                                                              ("v1/metrics", {})], unchecked)
    assert "SSL_CERT_FILE" in caplog.text
    assert "Install Certificates" in caplog.text


def test_metrics_refused_but_logs_taken_says_which(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, collector: str,
        caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(otel, "_warned", [])
    Collector.statuses = {"/v1/logs": 204, "/v1/metrics": 400}
    Collector.reply = b'otlp parse error: invalid temporality for metric "x"\n'
    sent = otel.payloads([telemetry.build(a_command(), "abc", __version__, AT)], 1,
                         __version__)
    with caplog.at_level("WARNING"):
        assert not otel.send(collector, "api-key=SECRET", sent)
    assert [path for path, _, _ in Collector.got] == ["/v1/logs", "/v1/metrics"]
    assert "logs sent; metrics refused: HTTP 400 otlp parse error" in caplog.text
    assert "SECRET" not in caplog.text


def a_closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_a_failed_send_never_breaks_the_command(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, collector: str) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "2")
    monkeypatch.setenv("JOURNEY_OTEL_ENDPOINT", f"http://127.0.0.1:{a_closed_port()}")
    assert cli.main(["apps"]) == 0
    Collector.status = 500
    monkeypatch.setenv("JOURNEY_OTEL_ENDPOINT", collector)
    assert cli.main(["apps"]) == 0
    assert len(telemetry.local.read(Workspace(tmp_path / "ws"))) == 2   # kept all the same

    def explodes(*args: object) -> int:
        raise ValueError("anything at all")

    assert not otel.send(collector, "", [("v1/logs", {})], post=explodes)
    assert not otel.send("file:///etc/passwd", "", [("v1/logs", {})], post=explodes)


def test_doctor_shows_the_level_and_the_host_never_the_headers() -> None:
    settings = Settings(telemetry="2", otel_endpoint="https://jo:pw@otlp.example.com:4318/v1"
                                                     "?token=t", otel_headers="api-key=SECRET")
    detail = telemetry_check(settings).detail
    assert "level 2" in detail
    assert "otlp.example.com:4318" in detail
    for hidden in ("SECRET", "jo:", "pw", "token", "/v1"):
        assert hidden not in detail
    assert "SECRET" not in repr(settings)
    assert "nothing is sent" in telemetry_check(Settings()).detail
    assert "nothing is recorded" in telemetry_check(Settings(telemetry="off")).detail


def test_the_level_and_endpoint_come_from_the_environment_and_are_checked() -> None:
    assert load_settings({}).telemetry == "local"
    assert load_settings({"JOURNEY_TELEMETRY": "OFF"}).telemetry == "off"
    with pytest.raises(ConfigError):
        load_settings({"JOURNEY_TELEMETRY": "3"})
    with pytest.raises(ConfigError):
        load_settings({"JOURNEY_OTEL_ENDPOINT": "otlp.example.com"})


def a_walked_app(home: Path) -> pipeline.Context:
    ws = Workspace(home)
    ctx = pipeline.Context(Settings(home=home), ws, find_app("wikipedia"), Platform.ANDROID)
    space = ctx.space
    space.root.mkdir(parents=True)
    space.book.write_text(json.dumps({"journeys": [
        {"id": "j1", "name": "Read Jo's saved list", "status": "completed",
         "origin": "research", "shots": []},
        {"id": "j2", "name": "Search", "status": "partial", "stopped_by": "out_of_moves",
         "origin": "research", "shots": []}]}), encoding="utf-8")
    space.source.write_text(json.dumps({"summary": {"screens": 10, "paths": 4},
                                        "notes": ["not read: Foo.kt"]}), encoding="utf-8")
    run = space.run("20261130T100000Z")
    run.root.mkdir(parents=True)
    run.meta.write_text(json.dumps({
        "run_id": "r", "model": "claude-opus-5-5", "effort": "medium",
        "prompt_version": "explore-14", "device": "emulator-5554", "moves": 2,
        "stopped": "no new journey", "started_at": "2026-11-30T10:00:00Z",
        "finished_at": "2026-11-30T10:05:00Z",
        "extra": {"screen_reads": {"median_s": 0.3, "p90_s": 1.5, "reads": 2}}}),
        encoding="utf-8")
    run.steps.write_text("\n".join(json.dumps({
        "seq": n, "journey_id": "j1", "screen": "Jo's private list", "thinking": "hmm",
        "outcome": "refused by the guard: sign in", "cost_usd": 0.25, "shot": "shots/1.png"})
        for n in (1, 2)) + "\n", encoding="utf-8")
    space.answer_key.write_text(json.dumps({"journeys": {
        "j1": {"name": "x", "real": True, "shown": True},
        "j2": {"name": "y", "real": False}}, "missed": ["Z"]}), encoding="utf-8")
    return ctx


def test_a_run_summary_is_counted_facts_only(tmp_path: Path) -> None:
    ctx = a_walked_app(tmp_path / "ws")
    summary = pipeline.run_summary(ctx, "explore", "wikipedia")
    assert summary is not None
    kept = telemetry.build(summary, "i", __version__, AT)["body"]
    text = json.dumps(kept)
    for private in ("Jo", "hmm", "shots/", "emulator-5554", "sign in", "Search"):
        assert private not in text
    assert kept["moves"] == 2
    assert kept["cost_usd"] == 0.5
    assert kept["seconds"] == 300.0
    assert kept["journeys"] == {"completed": 1, "partial": 1}
    assert kept["stop_reasons"] == {"out_of_moves": 1}
    assert kept["source"] == {"screens": 10, "paths": 4}
    assert kept["screen_read_median_s"] == 0.3
    assert {"id": "guard_refusals", "count": 2, "total": 2} in kept["signals"]
    assert all(set(s) == {"id", "count", "total"} for s in kept["signals"])
    assert kept["prompt_versions"][0] == "explore-14"
    gap = pipeline.reader_gap(ctx)
    assert gap is not None
    assert gap.notes == 1
    scored = pipeline.score_summary(ctx, "wikipedia")
    assert scored is not None
    assert scored.precision == 0.5
    assert scored.recall == 0.5


def test_a_walk_records_its_summary_after_the_command(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a_walked_app(tmp_path / "ws")
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "local")

    def walked(ctx: pipeline.Context, args: Any) -> int:
        args.walked = True
        return 0

    monkeypatch.setitem(cli.APP_COMMANDS, "explore", walked)
    assert cli.main(["explore", "wikipedia"]) == 0
    kinds = [e["kind"] for e in telemetry.local.read(Workspace(tmp_path / "ws"))]
    assert kinds == ["command", "run_summary", "score"]


def test_usage_adds_up_what_was_recorded(tmp_path: Path) -> None:
    ws, agreed = workspace(tmp_path), Consent("local")
    for event in (a_command(), a_command(), a_run(),
                  telemetry.Command("status", (), 2, "<1s"),
                  telemetry.Error("status", "ConfigError")):
        telemetry.record(ws, agreed, event, __version__)
    totals = telemetry.local.usage(telemetry.local.read(ws))
    assert totals["commands"] == {"apps": 2, "status": 1}
    assert totals["failed"] == {"status": 1}
    assert totals["errors"] == {"ConfigError": 1}
    assert totals["walks"] == {"runs": 1, "moves": 12, "cost_usd": 0.5, "seconds": 300.0}


def test_the_bench_reads_saved_source_maps_and_keys_and_changes_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = a_walked_app(tmp_path / "ws")
    before = sorted(p.stat().st_mtime_ns for p in ctx.space.root.rglob("*"))
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "local")
    out = tmp_path / "bench" / "results.json"
    assert cli.main(["bench", "--out", str(out)]) == 0
    results = json.loads(out.read_text(encoding="utf-8"))
    assert results["sources"] == [{"app": "wikipedia", "platform": "android", "screens": 10,
                                   "paths": 4, **dict.fromkeys(pipeline.SOURCE_COUNTS[2:], 0)}]
    assert results["scores"][0]["precision"] == 0.5
    assert sorted(p.stat().st_mtime_ns for p in ctx.space.root.rglob("*")) == before
    kinds = [e["kind"] for e in telemetry.local.read(Workspace(tmp_path / "ws"))]
    assert kinds == ["benchmark", "command"]


@pytest.fixture(autouse=True)
def _fresh_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts as a new process would: no failed send, no warning yet."""
    monkeypatch.setattr(otel, "_warned", [])
    monkeypatch.setattr(otel, "_said_http", [], raising=False)


def test_damaged_bookkeeping_never_fails_a_command_and_bad_lines_are_skipped(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, collector: str,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "2")
    monkeypatch.setenv("JOURNEY_OTEL_ENDPOINT", collector)
    ws = Workspace(tmp_path / "ws")
    ws.install.parent.mkdir(parents=True)
    ws.install.write_bytes(b"\xff\xfe not an id\n")
    good = telemetry.build(a_run(), "abc", __version__, AT)
    bad = {**good, "body": {**good["body"], "moves": "many", "cost_usd": [1]}}
    ws.telemetry.write_bytes(json.dumps(bad).encode() + b"\n\xff\xfe{\n")
    assert cli.main(["apps"]) == 0
    assert cli.main(["usage"]) == 0
    assert cli.main(["share", "--preview", "--level", "2"]) == 0
    assert telemetry.local.usage(telemetry.local.read(ws))["walks"]["moves"] == 0
    assert len(telemetry.local.install_id(ws)) == 16

    def broken(*args: object) -> None:
        raise ValueError("bookkeeping broke")

    monkeypatch.setattr(cli, "_record_use", broken)
    capsys.readouterr()
    assert cli.main(["apps"]) == 0


def test_the_first_record_says_so_once_and_a_new_workspace_is_never_committed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path / "ws"))
    monkeypatch.setenv("JOURNEY_TELEMETRY", "local")
    assert cli.main(["apps"]) == 0
    said = capsys.readouterr().err
    assert said.count("JOURNEY_TELEMETRY=off") == 1
    assert str(tmp_path / "ws" / "telemetry") in said
    assert (tmp_path / "ws" / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert cli.main(["apps"]) == 0
    assert "JOURNEY_TELEMETRY=off" not in capsys.readouterr().err


def test_an_own_apps_hash_uses_a_secret_that_is_never_recorded(tmp_path: Path) -> None:
    ws = workspace(tmp_path)
    install, salt = telemetry.local.install_id(ws), telemetry.local.salt(ws)
    assert salt == telemetry.local.salt(ws)
    assert salt != install
    telemetry.record(ws, Consent("local"), a_command(), __version__)
    assert salt not in ws.telemetry.read_text(encoding="utf-8")
    label = redact.app_label("acme-bank", False, salt)
    assert label != redact.app_label("acme-bank", False, install)


class Redirects(BaseHTTPRequestHandler):
    """Answers every POST with "go to /elsewhere", and takes whatever comes there."""

    landed: ClassVar[list[dict[str, str]]] = []

    def do_POST(self) -> None:
        self.send_response(302)
        self.send_header("Location", "/elsewhere")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        Redirects.landed.append({k.lower(): v for k, v in self.headers.items()})
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


def test_a_redirect_is_refused_and_the_key_never_follows_it() -> None:
    Redirects.landed = []
    server = HTTPServer(("127.0.0.1", 0), Redirects)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        sent = otel.payloads([telemetry.build(a_command(), "abc", __version__, AT)], 1,
                             __version__)
        assert not otel.send(f"http://127.0.0.1:{server.server_address[1]}",
                             "api-key=DUMMY", sent)
    finally:
        server.shutdown()
        server.server_close()
    assert Redirects.landed == []


def test_after_one_failed_send_nothing_more_is_tried_and_a_send_is_time_bound() -> None:
    timeouts: list[float] = []

    def slow(url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
        timeouts.append(timeout)
        threading.Event().wait(0.1)
        return 200

    assert otel.send("https://otlp.example.com", "", [("v1/logs", {}), ("v1/metrics", {})],
                     slow, timeout=0.3)
    assert timeouts[0] == pytest.approx(0.3, abs=0.05)
    assert timeouts[1] < 0.25                  # what was left of the 0.3, not 0.3 again

    def dead(*args: object) -> int:
        raise TimeoutError

    tried = Posts()
    assert not otel.send("https://otlp.example.com", "", [("v1/logs", {})], dead)
    assert not otel.send("https://otlp.example.com", "", [("v1/logs", {})], tried)
    assert tried.calls == []


def test_an_endpoint_with_a_query_keeps_it_last_and_plain_http_with_a_key_is_warned(
        caplog: pytest.LogCaptureFixture) -> None:
    assert otel.url_for("https://h/otlp?token=abc", "v1/logs") \
        == "https://h/otlp/v1/logs?token=abc"
    assert otel.url_for("https://h/otlp/v1/logs", "v1/metrics") == "https://h/otlp/v1/metrics"
    assert otel.url_for("http://127.0.0.1:4318/", "v1/logs") == "http://127.0.0.1:4318/v1/logs"
    with caplog.at_level("WARNING"):
        otel.send("http://127.0.0.1:4318", "api-key=SECRET", [("v1/logs", {})], Posts())
        assert "plain http" not in caplog.text
        for _ in range(2):
            otel.send("http://collector.example:4318", "api-key=SECRET", [("v1/logs", {})],
                      Posts())
    assert caplog.text.count("plain http") == 1
    assert "SECRET" not in caplog.text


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


def test_ctrl_c_during_a_send_gives_it_up_at_once_and_raises_nothing(
        monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(otel, "_warned", [])

    def hangs(*args: Any) -> int:
        _thread.interrupt_main()                   # Ctrl-C, while the send is waited for
        time.sleep(6)
        return 200

    began = time.monotonic()
    try:
        with caplog.at_level("WARNING"):
            taken = otel.send("https://otlp.example.com", "", [("v1/logs", {})], hangs,
                              timeout=6)
    except KeyboardInterrupt:
        pytest.fail("Ctrl-C during a telemetry send reached the command")
    assert not taken
    # well before the whole 6 seconds (a wide margin: a busy machine is not a failure)
    assert time.monotonic() - began < 3
    assert "logs not sent: interrupted" in caplog.text


def test_ctrl_c_while_the_use_is_recorded_leaves_the_commands_result_alone(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("JOURNEY_HOME", str(tmp_path))

    def interrupted(*args: Any) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_record_use", interrupted)
    assert cli.main(["apps"]) == 0                 # no traceback, and its own exit code
    assert "wikipedia" in capsys.readouterr().out


def test_the_telemetry_folder_is_never_committed(tmp_path: Path) -> None:
    space = Workspace(tmp_path / "workspace")
    space.home.mkdir(parents=True)                           # made by hand, before journey
    telemetry.local.install_id(space)
    assert (space.install.parent / ".gitignore").read_text(encoding="utf-8") == "*\n"


def test_home_folders_with_spaces_and_short_tokens_are_scrubbed() -> None:
    scrub = redact.scrub
    assert scrub("/Users/Jane Doe/projects/x") == "~/projects/x"
    assert "Doe" not in scrub("C:\\Users\\Jane Doe\\x")
    assert scrub("ghp_ab12cd34") == "[token]"
    assert scrub("key a1b2c3d4e5f6a7b8c9") == "key [token]"
    assert scrub("claude-sonnet-4-5-20250929") == "claude-sonnet-4-5-20250929"
    assert scrub("screen_read_median_s") == "screen_read_median_s"


def test_an_own_apps_label_is_recorded_as_it_was_made() -> None:
    """The label is journey's own salted hash, made to be recorded. Neither the rule for
    short tokens nor the one for long numbers may take it out."""
    assert redact.scrub("app-3f9c1a2b4d5e") == "app-3f9c1a2b4d5e"     # looks like a token
    assert redact.scrub("app-123456789012") == "app-123456789012"     # looks like a number
    assert redact.scrub("app-12ab34567890") == "app-12ab34567890"     # a number inside it
    labels = [redact.app_label(f"com.acme.app{n}", False, "a salt") for n in range(2000)]
    assert [label for label in labels if redact.scrub(label) != label] == []
    label = labels[0]
    assert redact.body("run_summary", {"app": label, "moves": 3}) == {"app": label, "moves": 3}
    assert redact.body("score", {"app": label})["app"] == label
    assert redact.body("benchmark", {"sources": [{"app": label, "screens": 4}]}) \
        == {"sources": [{"app": label, "screens": 4}]}
    assert redact.scrub(f"walk of {label} ended") == f"walk of {label} ended"
    # only the label's own shape is kept: a longer run that starts like one is still a token
    assert redact.scrub("app-3f9c1a2b4d5e6f708192") == "[token]"
    assert redact.scrub("myapp-3f9c1a2b4d5e99") == "[token]"


def test_the_events_file_stays_small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(telemetry.local, "MAX_BYTES", 2_000)
    space = Workspace(tmp_path)
    for n in range(100):
        telemetry.local.append(space, {"kind": "command", "n": n,
                                       "body": {"command": "status"}})
    assert space.telemetry.stat().st_size <= 2_100
    kept = telemetry.local.read(space)
    assert kept[-1]["n"] == 99                               # the newest is kept


def test_an_event_is_added_and_the_file_trimmed_under_one_lock(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Another journey command is in the middle of adding its event (it holds the lock):
    this one waits, and writes only when the other is done."""
    space = Workspace(tmp_path)
    telemetry.local.append(space, {"kind": "command", "n": 0, "body": {}})
    done = threading.Event()

    def add() -> None:
        telemetry.local.append(space, {"kind": "command", "n": 1, "body": {}})
        done.set()

    lock = space.telemetry.with_name(space.telemetry.name + ".lock")
    with lock.open("w", encoding="utf-8") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        threading.Thread(target=add, daemon=True).start()
        assert not done.wait(0.3)                            # it waits for the lock
        assert [e["n"] for e in telemetry.local.read(space)] == [0]
    assert done.wait(5)                                      # let go: now it is added
    assert [e["n"] for e in telemetry.local.read(space)] == [0, 1]
    # each trim writes a part file of its own, and leaves none behind
    parts: list[str] = []
    replace = os.replace

    def seen(src: Any, dst: Any) -> None:
        parts.append(Path(src).name)
        replace(src, dst)

    monkeypatch.setattr(telemetry.local, "MAX_BYTES", 300)
    monkeypatch.setattr(telemetry.local.os, "replace", seen)
    for n in range(2, 30):
        telemetry.local.append(space, {"kind": "command", "n": n, "body": {}})
    assert len(parts) > 1
    assert len(set(parts)) == len(parts)
    assert all(str(os.getpid()) in name for name in parts)
    assert list(space.telemetry.parent.glob("*.part")) == []


def test_commands_ending_together_each_keep_their_event(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(telemetry.local, "MAX_BYTES", 4_000)
    space = Workspace(tmp_path)
    failed: list[BaseException] = []

    def writer(who: int) -> None:
        try:
            for n in range(120):
                telemetry.local.append(space, {"kind": "command", "who": who, "n": n,
                                               "body": {"command": "status"}})
        except BaseException as err:
            failed.append(err)

    threads = [threading.Thread(target=writer, args=(who,)) for who in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert failed == []                                      # no FileNotFoundError
    lines = space.telemetry.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["kind"] for line in lines] == ["command"] * len(lines)
    last = {}
    for event in telemetry.local.read(space):
        last[event["who"]] = event["n"]
    newest = telemetry.local.read(space)[-1]
    assert last[newest["who"]] == 119                        # the last one written is there
    assert list(space.telemetry.parent.glob("*.part")) == []
