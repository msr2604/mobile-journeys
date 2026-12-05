"""Model calls through the Claude Code CLI, on the signed-in Claude plan.

Each call is one headless `claude -p` run that returns a JSON answer matching a schema. The
call is boxed in on purpose, because part of what the model reads (web pages, app screens)
is written by strangers:

- none of your settings, hooks, plugins, MCP servers, CLAUDE.md or memory are loaded
- the only tools are the ones the request needs: none, or web search/fetch. Screenshots
  travel inside the message itself, so a call that looks at the phone has no tools at all
  (and needs no extra turn to open a file)
- research keeps off blocked sites (source code, app downloads): page fetches are refused
  by permission rules, and a hook of journey's own (`search_guard.py`, passed with
  `--settings`) adds those sites to every web search's `blocked_domains`. If the hook
  fails, the tool call is refused, never run unfiltered
- the environment is scrubbed of API keys and Claude settings, so the plan is used and
  nothing leaks in from a parent session
"""

import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Any

from journey.errors import ConfigError, LLMError, PlanLimitError
from journey.llm.images import for_model
from journey.llm.port import Reply, Request

Runner = Callable[..., "subprocess.CompletedProcess[str]"]

EXE_ENV = "JOURNEY_CLAUDE"
TIMEOUT_S = 600.0           # one answer, start-up included
WEB_TIMEOUT_S = 1500.0      # a research probe: many searches and page reads
ISOLATE_ENV = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
HOOK_TIMEOUT_S = 30
# names of variables that hold a secret; none of them goes to the `claude` process
SECRET_NAME = re.compile(r"(?i)(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)")
GUARD = Path(__file__).with_name("search_guard.py")
# `onFailure: "block"` (a hook that cannot run refuses the call) needs this version or later
HOOKS_FAIL_SAFE = (2, 1, 295)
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
    behaves (an API key would bill the API instead of the plan), and without any variable
    whose name says it holds a key, token, secret or password (`GITHUB_TOKEN`,
    `AWS_SECRET_ACCESS_KEY`): the model call needs none of them."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("ANTHROPIC_", "CLAUDE_")) and k != "CLAUDECODE"
           and not SECRET_NAME.search(k)}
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
        self._hooks_checked = False
        self._lock = Lock()

    # ---- public --------------------------------------------------------------------
    def ask(self, request: Request) -> Reply:
        if request.web and request.images:
            raise LLMError("a call may read the web or look at screenshots, not both")
        self._require_plan()
        if request.web and request.blocked_domains:
            self._require_safe_hooks()
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="journey_call_") as tmp:
            box = Path(tmp)
            (box / "system.txt").write_text(request.system, encoding="utf-8")
            prompt = self.message(request) if request.images else "\n\n".join(
                p for p in (request.prefix, request.prompt) if p)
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
                     seconds=round(time.monotonic() - started, 1),
                     cost_usd=float(record.get("total_cost_usd") or 0))

    def message(self, request: Request) -> str:
        """The user message as one stream-json line: the screenshots, then the prompt."""
        content: list[dict[str, Any]] = []
        if request.prefix:                       # stable text first: it is cached
            content.append({"type": "text", "text": request.prefix})
        for png in request.images:
            data, media_type = for_model(png, self.image_max_side)
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": media_type,
                "data": base64.b64encode(data).decode("ascii")}})
        content.append({"type": "text", "text": request.prompt})
        return json.dumps({"type": "user",
                           "message": {"role": "user", "content": content}}) + "\n"

    def command(self, request: Request, box: Path) -> list[str]:
        output = "stream-json" if request.images else "json"
        cmd = [self._claude(), "-p", "--output-format", output, "--model", self.model,
               "--effort", self.effort, "--json-schema", json.dumps(request.schema),
               "--system-prompt-file", str(box / "system.txt"),
               "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
               "--restricted"]
        if request.web:
            cmd += ["--tools", "WebSearch,WebFetch", "--allowed-tools", "WebSearch WebFetch"]
            if request.blocked_domains:
                # a rule names one site, not its subdomains (gist.github.com): both
                cmd += ["--disallowed-tools", " ".join(
                    f"WebFetch(domain:{host})" for d in request.blocked_domains
                    for host in (d, f"*.{d}"))]
                # a permission rule takes no site for a search: the hook filters it
                cmd += ["--settings", json.dumps(guard_settings(request.blocked_domains))]
        else:
            cmd += ["--tools", ""]
        if request.images:
            cmd += ["--input-format", "stream-json", "--verbose"]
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
    def _require_safe_hooks(self) -> None:
        """Refuse to search with a Claude Code too old to block a call whose hook failed:
        there, a hook that cannot run lets the search through unfiltered."""
        with self._lock:
            if self._hooks_checked:
                return
            try:
                done = self._run([self._claude(), "--version"], capture_output=True,
                                 text=True, timeout=30, env=clean_env())
                found = re.search(r"(\d+)\.(\d+)\.(\d+)", done.stdout or "")
            except (OSError, subprocess.SubprocessError):
                found = None
            version = tuple(int(n) for n in found.groups()) if found else None
            if version is None or version < HOOKS_FAIL_SAFE:
                need = ".".join(map(str, HOOKS_FAIL_SAFE))
                raise ConfigError(
                    f"research needs Claude Code {need} or later, so that a search that "
                    "cannot be filtered is refused (`claude update`); found "
                    + (".".join(map(str, version)) if version else "no readable version"))
            self._hooks_checked = True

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


def guard_settings(blocked_domains: tuple[str, ...]) -> dict[str, Any]:
    """Settings for one research call: `search_guard.py` runs before every web search and
    page fetch, with the blocked sites as its arguments. `onFailure: "block"` refuses the
    call if the hook cannot start, crashes, times out or answers nonsense."""
    command = " ".join(shlex.quote(part) for part in
                       (sys.executable, "-I", str(GUARD), *blocked_domains))
    return {"hooks": {"PreToolUse": [{
        "matcher": "WebSearch|WebFetch",
        "hooks": [{"type": "command", "command": command, "timeout": HOOK_TIMEOUT_S,
                   "onFailure": "block"}]}]}}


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
        record = None
    if not isinstance(record, list) and (
            not isinstance(record, dict) or record.get("type", "result") != "result"):
        record = _stream_result(out)             # stream-json: one event per line
        if record is None:
            raise LLMError(f"claude gave no JSON result: {out[:200]!r}")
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


def _stream_result(out: str) -> dict[str, Any] | None:
    """The result record of a stream-json run: one JSON object per line, result last."""
    for line in reversed(out.splitlines()):
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict) and item.get("type") == "result":
            return item
    return None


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
