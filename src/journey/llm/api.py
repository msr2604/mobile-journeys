"""Model calls through the Anthropic API, for people without a Claude plan.

Opt-in only: set JOURNEY_BACKEND=api. Every call is billed to the API key's account, which
is why the default stays the Claude plan (journey.llm.claude_code) and why this adapter
never starts by itself. Needs the SDK: `pip install "mobile-journeys[api]"`.

Each call is one Messages request, boxed in the same way as a plan call:

- the answer is constrained to the request's JSON schema (structured outputs)
- tools only when the request needs them: Anthropic's own web search and fetch for
  research (blocked sites passed along), nothing at all for a screenshot call
- screenshots go inside the message, shrunk as for the plan
- the system prompt is cached, so the hundreds of explorer moves pay for it once

The cost of each call is worked out from its token counts and web searches at the published
list prices, each part priced as the model that answered it (a fallback model may answer),
so the dashboard's "Model cost" row means the same thing on both backends.
"""

import base64
import importlib
import json
import time
from types import ModuleType
from typing import Any

from journey.errors import ConfigError, LLMError
from journey.llm.images import for_model
from journey.llm.port import Reply, Request

MAX_TOKENS = 64_000              # streamed, so a long research answer is never cut short
MAX_CONTINUATIONS = 5            # resumes of a web search loop the server paused
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# (input, output, cache read) in dollars per million tokens; cache writes cost 1.25x input.
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}
WEB_SEARCH_PER_REQUEST = 10.0 / 1000     # dollars: web search is $10 per 1,000 searches


def load_sdk() -> ModuleType:
    try:
        return importlib.import_module("anthropic")
    except ImportError:
        raise ConfigError('JOURNEY_BACKEND=api needs the Anthropic SDK: '
                          'pip install "mobile-journeys[api]"') from None


class AnthropicAPILLM:
    def __init__(self, model: str, effort: str, image_max_side: int = 0,
                 client: Any = None) -> None:
        self.model = model
        self.effort = effort
        self.image_max_side = image_max_side
        self._client = client
        self._sdk: ModuleType | None = None

    # ---- public --------------------------------------------------------------------
    def ask(self, request: Request) -> Reply:
        if request.web and request.images:
            raise LLMError("a call may read the web or look at screenshots, not both")
        started = time.monotonic()
        params = self.params(request)
        messages: list[dict[str, Any]] = params.pop("messages")
        spent: list[tuple[str, Any]] = []        # (the model that answered, its usage)
        for _ in range(MAX_CONTINUATIONS + 1):
            message = self._send(params, messages)
            # with fallbacks on, a part may be answered by another model: priced as that one
            spent.append((str(getattr(message, "model", "") or self.model), message.usage))
            if message.stop_reason != "pause_turn":
                break
            # a paused web search loop: send the turn back and the server carries on
            messages = [*messages, {"role": "assistant", "content": message.content}]
        else:
            raise LLMError("the web search kept pausing; giving up")
        if message.stop_reason == "refusal":
            raise LLMError("the model declined to answer this request")
        if message.stop_reason == "max_tokens":
            raise LLMError("the answer was cut off at the token limit")
        texts = [b.text for b in message.content if getattr(b, "type", "") == "text"]
        data = answer_json(texts[-1] if texts else "")
        tokens_in = sum(_n(u, "input_tokens") + _n(u, "cache_read_input_tokens")
                        + _n(u, "cache_creation_input_tokens") for _, u in spent)
        return Reply(data=data, model=spent[-1][0], tokens_in=tokens_in,
                     tokens_out=sum(_n(u, "output_tokens") for _, u in spent),
                     seconds=round(time.monotonic() - started, 1),
                     cost_usd=round(sum(cost_of(m, u) for m, u in spent), 6))

    def params(self, request: Request) -> dict[str, Any]:
        """The Messages request for `request` (without the client call)."""
        content: list[dict[str, Any]] = []
        if request.prefix:                       # stable text first, cached across calls
            content.append({"type": "text", "text": request.prefix,
                            "cache_control": {"type": "ephemeral"}})
        for png in request.images:
            data, media_type = for_model(png, self.image_max_side)
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": media_type,
                "data": base64.standard_b64encode(data).decode("ascii")}})
        content.append({"type": "text", "text": request.prompt})
        params: dict[str, Any] = {
            "model": self.model, "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": request.system,
                        "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": self.effort, "format": {
                "type": "json_schema", "schema": strict_schema(request.schema)}},
            # a declined request is answered by the model the API picks for it, in the
            # same call, instead of failing the run
            "betas": [FALLBACK_BETA], "fallbacks": "default",
        }
        if request.web:
            blocked = list(request.blocked_domains)
            params["tools"] = [
                {"type": "web_search_20260209", "name": "web_search",
                 **({"blocked_domains": blocked} if blocked else {})},
                {"type": "web_fetch_20260209", "name": "web_fetch",
                 **({"blocked_domains": blocked} if blocked else {})}]
        return params

    def status(self) -> tuple[bool, str]:
        """(ok, why): the SDK is installed and credentials are set. Nothing is sent."""
        try:
            client = self._client_or_new()
        except ConfigError as err:
            return False, str(err)
        except Exception as err:          # the SDK's own "no credentials" error
            return False, f"Anthropic API credentials are missing: {err}"
        # the SDK builds a client without a key and only fails on the first call
        if not (getattr(client, "api_key", None) or getattr(client, "auth_token", None)):
            return False, "Anthropic API credentials are missing: set ANTHROPIC_API_KEY"
        return True, "Anthropic API (billed per call to the key's account)"

    # ---- private -------------------------------------------------------------------
    def _client_or_new(self) -> Any:
        if self._client is None:
            self._sdk = load_sdk()
            self._client = self._sdk.Anthropic()
        return self._client

    def _send(self, params: dict[str, Any], messages: list[dict[str, Any]]) -> Any:
        client = self._client_or_new()
        sdk = self._sdk
        try:
            with client.beta.messages.stream(**params, messages=messages) as stream:
                return stream.get_final_message()
        except Exception as err:
            if sdk is not None and isinstance(err, sdk.AuthenticationError):
                raise ConfigError("the Anthropic API key was refused") from err
            if sdk is not None and isinstance(err, sdk.APIError):
                raise LLMError(f"the API call failed: {str(err)[:200]}") from err
            raise


def strict_schema(schema: Any) -> Any:
    """`schema` with every object closed to extra fields, as structured outputs need."""
    if isinstance(schema, dict):
        out = {k: strict_schema(v) for k, v in schema.items()}
        if out.get("type") == "object":
            out.setdefault("additionalProperties", False)
        return out
    if isinstance(schema, list):
        return [strict_schema(v) for v in schema]
    return schema


def answer_json(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        try:
            data = json.loads(text[start:end + 1]) if 0 <= start < end else None
        except json.JSONDecodeError:
            data = None
    if not isinstance(data, dict):
        raise LLMError(f"the answer is not a JSON object: {text[:200]!r}")
    return data


def cost_of(model: str, usage: Any) -> float:
    """Dollars for one response at list prices: its tokens (0 for a model without a known
    price) plus the web searches it ran. Web fetches have no fee of their own."""
    searches = _n(getattr(usage, "server_tool_use", None), "web_search_requests")
    fees = searches * WEB_SEARCH_PER_REQUEST
    price = PRICES.get(model)
    if price is None:
        return fees
    per_in, per_out, per_read = price
    return fees + (_n(usage, "input_tokens") * per_in
                   + _n(usage, "cache_creation_input_tokens") * per_in * 1.25
                   + _n(usage, "cache_read_input_tokens") * per_read
                   + _n(usage, "output_tokens") * per_out) / 1_000_000


def _n(usage: Any, name: str) -> int:
    return int(getattr(usage, name, 0) or 0)
