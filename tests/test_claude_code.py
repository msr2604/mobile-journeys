"""The Claude Code adapter: how a call is boxed in, and how its answers are read."""

import base64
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
from journey.llm.images import for_model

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
    cmd, kwargs = runner.calls[1]
    assert cmd[cmd.index("--tools") + 1] == "WebSearch,WebFetch"
    # the site and every subdomain of it (gist.github.com): a rule names one site only
    assert cmd[cmd.index("--disallowed-tools") + 1] == (
        "WebFetch(domain:github.com) WebFetch(domain:*.github.com)")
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
