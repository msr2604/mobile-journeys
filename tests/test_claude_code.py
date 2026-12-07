"""The Claude Code adapter: how a call is boxed in, and how its answers are read."""

import base64
import io
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from fakes import PNG
from journey.errors import ConfigError, LLMError, PlanLimitError
from journey.llm import ClaudeCodeLLM, Request, ask_with_retry, search_guard
from journey.llm.claude_code import GUARD, clean_env
from journey.llm.images import for_model

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}
SIGNED_IN = json.dumps({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max"})


class Runner:
    """Stands in for subprocess.run: answers `auth status` and `--version`, then the
    scripted results."""

    def __init__(self, *results: Any, auth: str = SIGNED_IN,
                 version: str = "2.1.300 (Claude Code)") -> None:
        self.results = list(results)
        self.auth = auth
        self.version = version
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.files_seen: list[bool] = []

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((cmd, kwargs))
        if cmd[1:3] == ["auth", "status"]:
            return subprocess.CompletedProcess(cmd, 0, self.auth, "")
        if cmd[1:] == ["--version"]:
            return subprocess.CompletedProcess(cmd, 0, self.version, "")
        box = Path(kwargs["cwd"])
        self.files_seen.append((box / "system.txt").is_file()
                               and not list(box.glob("screen_*")))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        out, code, err = result if isinstance(result, tuple) else (result, 0, "")
        return subprocess.CompletedProcess(cmd, code, out, err)


def result(data: Any = None, **more: Any) -> str:
    return json.dumps({"type": "result", "structured_output": data, "result": "",
                       "usage": {"input_tokens": 10, "cache_read_input_tokens": 5,
                                 "output_tokens": 7}, **more})


def llm(runner: Runner) -> ClaudeCodeLLM:
    return ClaudeCodeLLM("claude-opus-5-5", "high", exe="/bin/claude", runner=runner)


def test_a_plain_call_gets_no_tools_and_no_settings() -> None:
    runner = Runner(result({"answer": "5"}))
    reply = llm(runner).ask(Request("system", "prompt", SCHEMA))
    cmd, kwargs = runner.calls[1]
    assert reply.data == {"answer": "5"}
    assert (reply.tokens_in, reply.tokens_out) == (15, 7)
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    assert cmd[cmd.index("--effort") + 1] == "high"
    assert cmd[cmd.index("--setting-sources") + 1] == ""
    for flag in ("--strict-mcp-config", "--no-session-persistence", "--restricted"):
        assert flag in cmd
    assert kwargs["input"] == "prompt"
    assert runner.files_seen == [True]


def sent(kwargs: dict[str, Any]) -> list[dict[str, Any]]:
    """The content blocks of the stream-json user message a call sent."""
    message = json.loads(kwargs["input"])
    assert message["type"] == "user"
    return list(message["message"]["content"])


def stream(data: Any) -> str:
    """What a stream-json run prints: a few event lines, then the result line."""
    return "\n".join([json.dumps({"type": "system", "subtype": "init"}),
                      json.dumps({"type": "assistant", "message": {}}), result(data)])


def test_screenshots_travel_inside_the_message_and_the_call_has_no_tools() -> None:
    """No file to open means no Read tool and no extra model turn."""
    runner = Runner(stream({"answer": "ok"}))
    reply = llm(runner).ask(Request("system", "what is on screen?", SCHEMA, images=(PNG,)))
    cmd, kwargs = runner.calls[1]
    assert reply.data == {"answer": "ok"}
    assert cmd[cmd.index("--tools") + 1] == ""
    assert "Read" not in " ".join(cmd)
    assert cmd[cmd.index("--input-format") + 1] == "stream-json"
    assert cmd[cmd.index("--output-format") + 1] == "stream-json"
    image, text = sent(kwargs)
    assert image["type"] == "image"
    assert base64.b64decode(image["source"]["data"]) == PNG
    assert image["source"]["media_type"] == "image/png"
    assert text == {"type": "text", "text": "what is on screen?"}
    assert runner.files_seen == [True]                # nothing but the system prompt on disk
    assert not Path(kwargs["cwd"]).exists()           # the folder is gone after the call


def test_a_stream_without_a_result_line_is_an_error() -> None:
    no_result = json.dumps({"type": "system", "subtype": "init"})
    with pytest.raises(LLMError, match="no JSON result"):
        llm(Runner(no_result)).ask(Request("s", "p", SCHEMA, images=(PNG,)))


def test_research_gets_web_tools_and_the_blocked_sites() -> None:
    runner = Runner(result({"answer": "ok"}))
    llm(runner).ask(Request("s", "p", SCHEMA, web=True, blocked_domains=("github.com",)))
    cmd, kwargs = runner.calls[-1]
    assert cmd[cmd.index("--tools") + 1] == "WebSearch,WebFetch"
    # the site and every subdomain of it (gist.github.com): a rule names one site only
    assert cmd[cmd.index("--disallowed-tools") + 1] == (
        "WebFetch(domain:github.com) WebFetch(domain:*.github.com)")
    assert "Read" not in cmd                          # the web and files never mix
    assert kwargs["timeout"] > 1000


def test_research_searches_go_through_the_guard_hook() -> None:
    runner = Runner(result({"answer": "ok"}))
    llm(runner).ask(Request("s", "p", SCHEMA, web=True,
                            blocked_domains=("github.com", "apkpure.com")))
    cmd, _ = runner.calls[-1]
    # the user's own settings stay out; only these flag settings load
    assert cmd[cmd.index("--setting-sources") + 1] == ""
    settings = json.loads(cmd[cmd.index("--settings") + 1])
    assert list(settings) == ["hooks"]
    (group,) = settings["hooks"]["PreToolUse"]
    assert group["matcher"] == "WebSearch|WebFetch"
    (hook,) = group["hooks"]
    assert hook["type"] == "command"
    assert hook["onFailure"] == "block"               # a broken hook refuses the search
    assert 0 < hook["timeout"] <= 60
    argv = shlex.split(hook["command"])
    assert argv[:3] == [sys.executable, "-I", str(GUARD)]
    assert GUARD.is_file()
    assert argv[3:] == ["github.com", "apkpure.com"]


def test_the_written_hook_command_runs_and_filters_a_search() -> None:
    runner = Runner(result({"answer": "ok"}))
    llm(runner).ask(Request("s", "p", SCHEMA, web=True, blocked_domains=("github.com",)))
    cmd, _ = runner.calls[-1]
    hook = json.loads(cmd[cmd.index("--settings") + 1])["hooks"]["PreToolUse"][0]["hooks"][0]
    out = run_shell(hook["command"], {"tool_name": "WebSearch",
                                      "tool_input": {"query": "app tour"}})
    assert out.returncode == 0, out.stderr
    updated = json.loads(out.stdout)["hookSpecificOutput"]["updatedInput"]
    assert updated == {"query": "app tour", "blocked_domains": ["github.com"]}


def test_a_web_call_without_blocked_sites_gets_no_hook() -> None:
    runner = Runner(result({"answer": "ok"}))
    llm(runner).ask(Request("s", "p", SCHEMA, web=True))
    cmd, _ = runner.calls[-1]
    assert "--settings" not in cmd
    assert not any(c[1:] == ["--version"] for c, _ in runner.calls)


@pytest.mark.parametrize("version", ["2.1.294 (Claude Code)", "", "claude"])
def test_research_refuses_a_claude_code_that_would_run_a_failed_hook(version: str) -> None:
    runner = Runner(result({"answer": "ok"}), version=version)
    with pytest.raises(ConfigError, match=r"2\.1\.295"):
        llm(runner).ask(Request("s", "p", SCHEMA, web=True, blocked_domains=("github.com",)))
    assert all(c[1:] in (["auth", "status"], ["--version"]) for c, _ in runner.calls)


def test_the_version_is_checked_once() -> None:
    runner = Runner(result({"answer": "a"}), result({"answer": "b"}))
    model = llm(runner)
    for _ in range(2):
        model.ask(Request("s", "p", SCHEMA, web=True, blocked_domains=("github.com",)))
    assert sum(c[1:] == ["--version"] for c, _ in runner.calls) == 1


# ---- the hook script itself: hook JSON in on stdin, a decision out ---------------------
def run_shell(command: str, event: Any) -> subprocess.CompletedProcess[str]:
    stdin = event if isinstance(event, str) else json.dumps(event)
    # through a shell, as Claude Code runs a hook's command
    return subprocess.run(["/bin/sh", "-c", command], input=stdin, capture_output=True,
                          text=True, timeout=30, check=False)


def guard(event: Any, *blocked: str) -> subprocess.CompletedProcess[str]:
    command = " ".join(shlex.quote(p) for p in (sys.executable, "-I", str(GUARD), *blocked))
    return run_shell(command, event)


def answer(done: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    assert done.returncode == 0, done.stderr
    out: dict[str, Any] = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    return out


def search_event(**tool_input: Any) -> dict[str, Any]:
    return {"session_id": "x", "hook_event_name": "PreToolUse", "tool_name": "WebSearch",
            "tool_input": {"query": "podcast app", **tool_input}, "tool_use_id": "toolu_1"}


def test_the_hook_adds_the_blocked_sites_to_a_search() -> None:
    out = answer(guard(search_event(), "github.com", "apkpure.com"))
    assert out["permissionDecision"] == "allow"
    assert out["updatedInput"] == {"query": "podcast app",
                                   "blocked_domains": ["github.com", "apkpure.com"]}


def test_the_hook_keeps_the_models_own_blocked_sites_and_other_fields() -> None:
    out = answer(guard(search_event(blocked_domains=["reddit.com", "github.com"],
                                    mode="standard"), "github.com"))
    assert out["updatedInput"] == {"query": "podcast app", "mode": "standard",
                                   "blocked_domains": ["github.com", "reddit.com"]}


def test_a_search_limited_to_some_sites_drops_the_blocked_ones() -> None:
    # the two lists cannot go together; allowed sites clear of every blocked one already
    # keep the blocked ones out, and a parent site would let a blocked subdomain in
    event = search_event(allowed_domains=["play.google.com", "gist.github.com",
                                          "githubusercontent.com", "https://GitHub.com/x"])
    out = answer(guard(event, "github.com", "raw.githubusercontent.com"))
    assert out["permissionDecision"] == "allow"
    assert out["updatedInput"] == {"query": "podcast app",
                                   "allowed_domains": ["play.google.com"]}


def test_a_search_limited_to_blocked_sites_only_is_refused() -> None:
    out = answer(guard(search_event(allowed_domains=["github.com"]), "github.com"))
    assert out["permissionDecision"] == "deny"
    assert "blocked" in out["permissionDecisionReason"]


@pytest.mark.parametrize(("url", "refused"), [
    ("https://github.com/acme/app", True), ("https://gist.github.com/x", True),
    ("http://GITHUB.COM./", True), ("", True),
    ("https://notgithub.com/", False), ("https://example.com/?ref=github.com", False),
    # a copy of a page there names it in its path: an archive, a reader proxy
    ("https://web.archive.org/web/2026/https://github.com/acme/app", True),
    ("https://r.jina.ai/https://github.com/acme/app", True),
    ("https://example.com/fetch/https%3A%2F%2Fgithub.com%2Facme", True),
    ("https://example.com/notgithub.com", False)])
def test_the_hook_refuses_a_page_fetch_on_a_blocked_site(url: str, refused: bool) -> None:
    done = guard({"tool_name": "WebFetch", "tool_input": {"url": url, "prompt": "?"}},
                 "github.com")
    if refused:
        assert answer(done)["permissionDecision"] == "deny"
    else:
        assert (done.returncode, done.stdout) == (0, "")   # left to the usual rules


def test_the_hook_lets_other_tools_be() -> None:
    done = guard({"tool_name": "Read", "tool_input": {"file_path": "/x"}}, "github.com")
    assert (done.returncode, done.stdout) == (0, "")


@pytest.mark.parametrize("stdin", ["", "not json", "[]",
                                   json.dumps({"tool_name": "WebSearch"})])
def test_a_hook_input_it_cannot_read_refuses_the_call(stdin: str) -> None:
    done = guard(stdin, "github.com")
    assert done.returncode == search_guard.BLOCK == 2   # exit 2: Claude Code refuses it
    assert done.stdout == ""
    assert "search guard" in done.stderr


def test_a_hook_without_blocked_sites_refuses_the_call() -> None:
    assert guard(search_event()).returncode == 2


def test_web_and_screenshots_cannot_be_combined() -> None:
    with pytest.raises(LLMError):
        llm(Runner()).ask(Request("s", "p", SCHEMA, images=(PNG,), web=True))


def test_the_environment_is_scrubbed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret")
    monkeypatch.setenv("CLAUDE_CODE_SIMPLE", "1")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("HOME", "/home/someone")
    env = clean_env()
    assert "ANTHROPIC_API_KEY" not in env
    assert "CLAUDE_CODE_SIMPLE" not in env
    assert "CLAUDECODE" not in env
    assert env["HOME"] == "/home/someone"
    assert env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"


def test_no_key_token_or_secret_reaches_the_model_call(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY", "OPENAI_API_KEY", "DB_PASSWORD"):
        monkeypatch.setenv(name, "secret")
    monkeypatch.setenv("PATH", "/usr/bin")
    env = clean_env()
    assert not any(v == "secret" for v in env.values())
    assert env["PATH"] == "/usr/bin"


@pytest.mark.parametrize("auth", [
    json.dumps({"loggedIn": False}),
    json.dumps({"loggedIn": True, "authMethod": "api_key"}),
    "not json",
])
def test_it_refuses_to_run_unless_signed_in_to_a_plan(auth: str) -> None:
    with pytest.raises(ConfigError):
        llm(Runner(auth=auth)).ask(Request("s", "p", SCHEMA))


def test_the_plan_is_checked_once() -> None:
    runner = Runner(result({"answer": "1"}), result({"answer": "2"}))
    model = llm(runner)
    model.ask(Request("s", "p", SCHEMA))
    model.ask(Request("s", "p", SCHEMA))
    assert sum(1 for cmd, _ in runner.calls if cmd[1:3] == ["auth", "status"]) == 1


def test_an_answer_wrapped_in_text_is_still_read() -> None:
    runner = Runner(json.dumps({"type": "result", "result": 'Sure: {"answer": "x"} done'}))
    assert llm(runner).ask(Request("s", "p", SCHEMA)).data == {"answer": "x"}


@pytest.mark.parametrize("output", [
    json.dumps({"type": "result", "is_error": True, "result": "You have hit your limit"}),
    json.dumps({"type": "result", "result": "Usage limit reached; limit will reset at 9pm"}),
    ("", 1, "Claude usage limit reached"),
])
def test_a_plan_limit_is_told_apart_from_other_failures(output: Any) -> None:
    with pytest.raises(PlanLimitError):
        llm(Runner(output)).ask(Request("s", "p", SCHEMA))


@pytest.mark.parametrize("output", [
    "not json at all",
    json.dumps({"type": "result", "is_error": True, "result": "overloaded"}),
    json.dumps({"type": "result", "result": "no braces here"}),
    json.dumps({"type": "result", "structured_output": ["a", "list"]}),
    ("", 2, "crashed"),
    subprocess.TimeoutExpired("claude", 600),
])
def test_unusable_answers_raise_a_model_error(output: Any) -> None:
    with pytest.raises(LLMError) as caught:
        llm(Runner(output)).ask(Request("s", "p", SCHEMA))
    assert not isinstance(caught.value, PlanLimitError)


def test_a_failed_call_is_retried_but_a_plan_limit_is_not() -> None:
    runner = Runner("garbage", result({"answer": "second try"}))
    assert ask_with_retry(llm(runner), Request("s", "p", SCHEMA)).data == {"answer": "second try"}
    limited = Runner(("", 1, "usage limit reached"), result({"answer": "never asked"}))
    with pytest.raises(PlanLimitError):
        ask_with_retry(llm(limited), Request("s", "p", SCHEMA))
    assert len(limited.results) == 1


def big_png(width: int = 1080, height: int = 2400) -> bytes:
    image = pytest.importorskip("PIL.Image")
    out = io.BytesIO()
    image.new("RGB", (width, height), (30, 90, 200)).save(out, format="PNG")
    return out.getvalue()


def test_the_models_copy_of_a_screenshot_is_shrunk() -> None:
    image = pytest.importorskip("PIL.Image")
    data, media_type = for_model(big_png(), max_side=1200)
    assert media_type == "image/jpeg"
    assert image.open(io.BytesIO(data)).size == (540, 1200)


def test_a_small_or_unshrinkable_screenshot_goes_out_as_it_is() -> None:
    pytest.importorskip("PIL.Image")
    assert for_model(big_png(300, 600), max_side=1200)[1] == "image/png"   # small enough
    assert for_model(PNG, max_side=0) == (PNG, "image/png")                # shrinking off
    assert for_model(b"not an image", max_side=1200) == (b"not an image", "image/png")


def test_the_call_sends_the_shrunk_copy() -> None:
    runner = Runner(result({"answer": "ok"}))
    model = ClaudeCodeLLM("claude-opus-5-5", "high", exe="/bin/claude", runner=runner,
                          image_max_side=1200)
    model.ask(Request("system", "what is on screen?", SCHEMA, images=(big_png(),)))
    image, _ = sent(runner.calls[1][1])
    assert image["source"]["media_type"] == "image/jpeg"


def test_the_cost_the_tool_reports_is_kept() -> None:
    reply = llm(Runner(result({"answer": "5"}, total_cost_usd=0.0123))).ask(
        Request("system", "prompt", SCHEMA))
    assert reply.cost_usd == 0.0123
    assert llm(Runner(result({"answer": "5"}))).ask(Request("s", "p", SCHEMA)).cost_usd == 0


def test_the_stable_part_of_the_prompt_goes_first_so_it_is_cached() -> None:
    runner = Runner(stream({"answer": "ok"}))
    llm(runner).ask(Request("system", "this screen", SCHEMA, images=(PNG,),
                            prefix="the journey list"))
    first, image, last = sent(runner.calls[1][1])
    assert first == {"type": "text", "text": "the journey list"}
    assert image["type"] == "image"
    assert last["text"] == "this screen"
    runner = Runner(result({"answer": "ok"}))
    llm(runner).ask(Request("system", "question", SCHEMA, prefix="background"))
    assert runner.calls[1][1]["input"] == "background\n\nquestion"
