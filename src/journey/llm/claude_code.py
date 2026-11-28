"""Model calls through the Claude Code CLI, on the signed-in Claude plan.

Each call is one headless `claude -p` run that returns a JSON answer matching a schema. The
call is boxed in on purpose, because part of what the model reads (web pages, app screens)
is written by strangers:

- no settings, hooks, plugins, MCP servers, CLAUDE.md or memory are loaded
- the only tools are the ones the request needs: none; Read on a private temp folder that
  holds the screenshots; or web search/fetch (never both files and web)
- file tools are restricted to that temp folder, so a screen cannot ask for other files
- the environment is scrubbed of API keys and Claude settings, so the plan is used and
  nothing leaks in from a parent session
"""

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Any

from journey.errors import ConfigError, LLMError, PlanLimitError
from journey.llm.images import write_for_model
from journey.llm.port import Reply, Request

Runner = Callable[..., "subprocess.CompletedProcess[str]"]

EXE_ENV = "JOURNEY_CLAUDE"
TIMEOUT_S = 600.0           # one answer, start-up included
WEB_TIMEOUT_S = 1500.0      # a research probe: many searches and page reads
ISOLATE_ENV = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
LIMIT_WORDS = ("usage limit", "limit reached", "out of usage", "hit your limit",
               "limit will reset", "reached your limit")


def find_claude() -> str:
    candidates = (os.environ.get(EXE_ENV), shutil.which("claude"),
                  str(Path.home() / ".npm-global" / "bin" / "claude"),
                  str(Path.home() / ".claude" / "local" / "claude"))
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise ConfigError("the Claude Code CLI (`claude`) was not found; install it, then run "
                      "`claude auth login` yourself")


def clean_env() -> dict[str, str]:
    """The parent's environment without anything that changes how Claude Code signs in or
    behaves (an API key would bill the API instead of the plan)."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("ANTHROPIC_", "CLAUDE_")) and k != "CLAUDECODE"}
    return env | ISOLATE_ENV


class ClaudeCodeLLM:
    def __init__(self, model: str, effort: str, exe: str | None = None,
                 runner: Runner = subprocess.run, image_max_side: int = 0) -> None:
        self.model = model
        self.effort = effort
        self.image_max_side = image_max_side     # 0: screenshots go out full size
        self._exe = exe
        self._run = runner
        self._plan_checked = False
        self._lock = Lock()

    # ---- public --------------------------------------------------------------------
    def ask(self, request: Request) -> Reply:
        if request.web and request.images:
            raise LLMError("a call may read the web or look at screenshots, not both")
        self._require_plan()
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="journey_call_") as tmp:
            box = Path(tmp)
            (box / "system.txt").write_text(request.system, encoding="utf-8")
            files = [str(write_for_model(png, box, f"screen_{i}", self.image_max_side))
                     for i, png in enumerate(request.images)]
            prompt = request.prompt
            if files:
                prompt = ("Screenshots of the phone screen; read them first with the Read "
                          f"tool: {', '.join(files)}\n\n{request.prompt}")
            timeout = WEB_TIMEOUT_S if request.web else TIMEOUT_S
            try:
                done = self._run(self.command(request, box), input=prompt, capture_output=True,
                                 text=True, timeout=timeout, cwd=tmp, env=clean_env())
            except subprocess.TimeoutExpired:
                raise LLMError(f"the model call took over {timeout:g} s") from None
        data, record = parse_result(done)
        usage = record.get("usage") or {}
        tokens_in = sum(int(usage.get(k) or 0) for k in
                        ("input_tokens", "cache_read_input_tokens",
                         "cache_creation_input_tokens"))
        return Reply(data=data, model=self.model, tokens_in=tokens_in,
                     tokens_out=int(usage.get("output_tokens") or 0),
                     seconds=round(time.monotonic() - started, 1))

    def command(self, request: Request, box: Path) -> list[str]:
        cmd = [self._claude(), "-p", "--output-format", "json", "--model", self.model,
               "--effort", self.effort, "--json-schema", json.dumps(request.schema),
               "--system-prompt-file", str(box / "system.txt"),
               "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
               "--restricted"]
        if request.web:
            cmd += ["--tools", "WebSearch,WebFetch", "--allowed-tools", "WebSearch WebFetch"]
            if request.blocked_domains:
                cmd += ["--disallowed-tools",
                        " ".join(f"WebFetch(domain:{d})" for d in request.blocked_domains)]
        elif request.images:
            # "//" makes the permission rule an absolute path
            cmd += ["--tools", "Read", "--allowed-tools", f"Read(/{box}/**)",
                    "--add-dir", str(box)]
        else:
            cmd += ["--tools", ""]
        return cmd

    def plan_status(self) -> tuple[bool, str]:
        """(ok, why): signed in with a Claude subscription, in the same clean environment
        the calls use. An API-key sign-in would be billed per call, so it is refused."""
        try:
            done = self._run([self._claude(), "auth", "status"], capture_output=True,
                             text=True, timeout=30, env=clean_env())
            status = json.loads(done.stdout or "{}")
        except (OSError, ValueError, subprocess.SubprocessError) as err:
            return False, f"could not read the Claude Code sign-in: {err}"
        if not status.get("loggedIn"):
            return False, "Claude Code is not signed in: run `claude auth login` yourself"
        if status.get("authMethod") != "claude.ai" or not status.get("subscriptionType"):
            return False, (f"Claude Code is signed in with {status.get('authMethod')!r}, not "
                           "a Claude plan; its calls would be billed to the API")
        return True, f"Claude plan ({status['subscriptionType']})"

    # ---- private -------------------------------------------------------------------
    def _claude(self) -> str:
        if self._exe is None:
            self._exe = find_claude()
        return self._exe

    def _require_plan(self) -> None:
        with self._lock:
            if self._plan_checked:
                return
            ok, why = self.plan_status()
            if not ok:
                raise ConfigError(why)
            self._plan_checked = True


def parse_result(done: "subprocess.CompletedProcess[str]") -> tuple[dict[str, Any], dict[str, Any]]:
    """(the structured answer, Claude Code's result record) from a finished call."""
    out = (done.stdout or "").strip()
    if done.returncode != 0 and not out:
        err = (done.stderr or "")[:300]
        if _is_limit(err):
            raise PlanLimitError(f"Claude plan limit: {err}")
        raise LLMError(f"claude exited {done.returncode}: {err}")
    try:
        record = json.loads(out)
    except json.JSONDecodeError:
        raise LLMError(f"claude gave no JSON result: {out[:200]!r}") from None
    if isinstance(record, list):         # some versions print the whole message list
        record = next((r for r in reversed(record)
                       if isinstance(r, dict) and r.get("type") == "result"), {})
    text = str(record.get("result") or "")
    if record.get("is_error"):
        if _is_limit(text):
            raise PlanLimitError(f"Claude plan limit: {text[:200]}")
        raise LLMError(f"the model call failed: {text[:200]}")
    data = record.get("structured_output")
    if data is None:
        data = _json_in(text)
    if not isinstance(data, dict):
        raise LLMError(f"the answer is not a JSON object: {text[:200]!r}")
    return data, record


def _json_in(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    if _is_limit(text):
        raise PlanLimitError(f"Claude plan limit: {text[:200]}")
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass
    raise LLMError(f"the answer is not JSON: {text[:200]!r}")


def _is_limit(text: str) -> bool:
    low = text.lower()
    return any(word in low for word in LIMIT_WORDS)
