"""The Claude Code adapter: how a call is boxed in, and how its answers are read."""

import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from fakes import PNG
from journey.errors import ConfigError, LLMError, PlanLimitError
from journey.llm import ClaudeCodeLLM, Request, ask_with_retry
from journey.llm.claude_code import clean_env
from journey.llm.images import write_for_model

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}
SIGNED_IN = json.dumps({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max"})


class Runner:
    """Stands in for subprocess.run: answers `auth status`, then the scripted results."""

    def __init__(self, *results: Any, auth: str = SIGNED_IN) -> None:
        self.results = list(results)
        self.auth = auth
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.files_seen: list[bool] = []

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((cmd, kwargs))
        if cmd[1:3] == ["auth", "status"]:
            return subprocess.CompletedProcess(cmd, 0, self.auth, "")
        box = Path(kwargs["cwd"])
        self.files_seen.append((box / "system.txt").is_file() and
                               all(p.read_bytes() == PNG for p in box.glob("screen_*.png")))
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


def test_screenshots_are_readable_only_inside_the_calls_own_folder() -> None:
    runner = Runner(result({"answer": "ok"}))
    llm(runner).ask(Request("system", "what is on screen?", SCHEMA, images=(PNG,)))
    cmd, kwargs = runner.calls[1]
    box = kwargs["cwd"]
    assert cmd[cmd.index("--tools") + 1] == "Read"
    assert cmd[cmd.index("--allowed-tools") + 1] == f"Read(/{box}/**)"
    assert cmd[cmd.index("--add-dir") + 1] == box
    assert "screen_0.png" in kwargs["input"]
    assert not Path(box).exists()                     # the folder is gone after the call


def test_research_gets_web_tools_and_the_blocked_sites() -> None:
    runner = Runner(result({"answer": "ok"}))
    llm(runner).ask(Request("s", "p", SCHEMA, web=True, blocked_domains=("github.com",)))
    cmd, kwargs = runner.calls[1]
    assert cmd[cmd.index("--tools") + 1] == "WebSearch,WebFetch"
    assert cmd[cmd.index("--disallowed-tools") + 1] == "WebFetch(domain:github.com)"
    assert "Read" not in cmd                          # the web and files never mix
    assert kwargs["timeout"] > 1000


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


def test_the_models_copy_of_a_screenshot_is_shrunk(tmp_path: Path) -> None:
    image = pytest.importorskip("PIL.Image")
    written = write_for_model(big_png(), tmp_path, "screen_0", max_side=1200)
    assert written.name == "screen_0.jpg"
    assert image.open(written).size == (540, 1200)
    assert list(tmp_path.iterdir()) == [written]            # no full-size copy left behind


def test_a_small_or_unshrinkable_screenshot_goes_out_as_it_is(tmp_path: Path) -> None:
    pytest.importorskip("PIL.Image")
    small = write_for_model(big_png(300, 600), tmp_path, "a", max_side=1200)
    assert small.suffix == ".png"                           # already small enough
    untouched = write_for_model(PNG, tmp_path, "b", max_side=0)
    assert untouched.read_bytes() == PNG                    # shrinking switched off
    broken = write_for_model(b"not an image", tmp_path, "c", max_side=1200)
    assert broken.read_bytes() == b"not an image"           # never fails the call


def test_the_call_points_the_model_at_the_shrunk_file() -> None:
    runner = Runner(result({"answer": "ok"}))
    model = ClaudeCodeLLM("claude-opus-5-5", "high", exe="/bin/claude", runner=runner,
                          image_max_side=1200)
    model.ask(Request("system", "what is on screen?", SCHEMA, images=(big_png(),)))
    assert "screen_0.jpg" in runner.calls[1][1]["input"]
