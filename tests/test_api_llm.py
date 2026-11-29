"""The Anthropic API adapter (opt-in): what it sends, and how it reads the answer back.

No SDK and no key are needed: a fake client stands in for `anthropic.Anthropic()`.
"""

import base64
import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from fakes import PNG
from journey.config import load_settings
from journey.errors import ConfigError, LLMError
from journey.llm import AnthropicAPILLM, Request
from journey.llm.api import cost_of, strict_schema

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"},
                                           "parts": {"type": "array", "items": {
                                               "type": "object", "properties": {
                                                   "x": {"type": "string"}}}}}}


@dataclass
class Usage:
    input_tokens: int = 10
    output_tokens: int = 50
    cache_read_input_tokens: int = 1000
    cache_creation_input_tokens: int = 0


@dataclass
class Block:
    type: str
    text: str = ""


@dataclass
class Message:
    content: list[Block]
    stop_reason: str = "end_turn"
    usage: Usage = field(default_factory=Usage)
    model: str = "claude-opus-5-5"


class Stream:
    def __init__(self, message: Message) -> None:
        self.message = message

    def __enter__(self) -> "Stream":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def get_final_message(self) -> Message:
        return self.message


class FakeClient:
    """Answers `client.beta.messages.stream(...)` with scripted messages."""

    def __init__(self, *replies: Message) -> None:
        self.replies = list(replies)
        self.sent: list[dict[str, Any]] = []
        self.beta = self
        self.messages = self

    def stream(self, **params: Any) -> Stream:
        self.sent.append(params)
        return Stream(self.replies.pop(0))


def answer(data: dict[str, Any], **more: Any) -> Message:
    return Message([Block("text", json.dumps(data))], **more)


def model(client: FakeClient) -> AnthropicAPILLM:
    return AnthropicAPILLM("claude-opus-5-5", "medium", client=client)


def test_a_screenshot_call_has_no_tools_and_the_image_inside_the_message() -> None:
    client = FakeClient(answer({"answer": "Home"}))
    reply = model(client).ask(Request("system", "what is on screen?", SCHEMA, images=(PNG,)))
    sent = client.sent[0]
    assert reply.data == {"answer": "Home"}
    assert "tools" not in sent
    image, text = sent["messages"][0]["content"]
    assert base64.standard_b64decode(image["source"]["data"]) == PNG
    assert text == {"type": "text", "text": "what is on screen?"}
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}   # paid for once
    assert sent["output_config"]["effort"] == "medium"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["fallbacks"] == "default"


def test_research_gets_web_search_and_fetch_with_the_blocked_sites() -> None:
    client = FakeClient(answer({"answer": "ok"}))
    model(client).ask(Request("s", "p", SCHEMA, web=True, blocked_domains=("github.com",)))
    tools = client.sent[0]["tools"]
    assert [t["name"] for t in tools] == ["web_search", "web_fetch"]
    assert all(t["blocked_domains"] == ["github.com"] for t in tools)


def test_web_and_screenshots_cannot_be_combined() -> None:
    with pytest.raises(LLMError):
        model(FakeClient()).ask(Request("s", "p", SCHEMA, images=(PNG,), web=True))


def test_a_paused_web_search_is_resumed_and_every_part_is_counted() -> None:
    paused = Message([Block("server_tool_use")], stop_reason="pause_turn")
    client = FakeClient(paused, answer({"answer": "done"}))
    reply = model(client).ask(Request("s", "p", SCHEMA, web=True))
    assert reply.data == {"answer": "done"}
    assert len(client.sent) == 2
    assert client.sent[1]["messages"][-1]["role"] == "assistant"   # the paused turn, sent back
    assert reply.tokens_out == 100


def test_a_refusal_or_a_cut_off_answer_is_an_error() -> None:
    with pytest.raises(LLMError, match="declined"):
        model(FakeClient(Message([], stop_reason="refusal"))).ask(Request("s", "p", SCHEMA))
    with pytest.raises(LLMError, match="cut off"):
        model(FakeClient(answer({}, stop_reason="max_tokens"))).ask(Request("s", "p", SCHEMA))


def test_the_cost_is_worked_out_from_list_prices() -> None:
    reply = model(FakeClient(answer({"answer": "x"}))).ask(Request("s", "p", SCHEMA))
    # 10 in at $4, 1000 cache reads at $0.20, 50 out at $20 (per million)
    assert reply.cost_usd == pytest.approx((10 * 4 + 1000 * 0.2 + 50 * 20) / 1e6)
    assert reply.tokens_in == 1010
    assert cost_of("some-unknown-model", Usage()) == 0


@dataclass
class ServerTools:
    web_search_requests: int = 0


@dataclass
class SearchUsage(Usage):
    server_tool_use: ServerTools | None = None


def test_web_searches_are_charged_and_a_missing_count_is_no_charge() -> None:
    tokens = (10 * 4 + 1000 * 0.2 + 50 * 20) / 1e6
    searched = answer({"answer": "x"}, usage=SearchUsage(server_tool_use=ServerTools(3)))
    reply = model(FakeClient(searched)).ask(Request("s", "p", SCHEMA, web=True))
    assert reply.cost_usd == pytest.approx(tokens + 3 * 10 / 1000)     # $10 per 1,000
    no_field = answer({"answer": "x"}, usage=SearchUsage(server_tool_use=None))
    assert model(FakeClient(no_field)).ask(Request("s", "p", SCHEMA)).cost_usd == \
        pytest.approx(tokens)


def test_each_call_is_priced_by_the_model_that_answered_it() -> None:
    paused = Message([Block("server_tool_use")], stop_reason="pause_turn")
    fell_back = answer({"answer": "x"}, model="claude-sonnet-5-5")
    reply = model(FakeClient(paused, fell_back)).ask(Request("s", "p", SCHEMA, web=True))
    opus = (10 * 4 + 1000 * 0.2 + 50 * 20) / 1e6
    sonnet = (10 * 2 + 1000 * 0.1 + 50 * 10) / 1e6
    assert reply.cost_usd == pytest.approx(opus + sonnet)
    assert reply.model == "claude-sonnet-5-5"


def test_every_object_in_the_schema_is_closed_to_extra_fields() -> None:
    closed = strict_schema(SCHEMA)
    assert closed["additionalProperties"] is False
    assert closed["properties"]["parts"]["items"]["additionalProperties"] is False
    assert "additionalProperties" not in SCHEMA                  # the original is untouched


def test_the_api_is_used_only_when_asked_for() -> None:
    assert load_settings({}).backend == "plan"
    assert load_settings({"JOURNEY_BACKEND": "api"}).backend == "api"
    with pytest.raises(ConfigError):
        load_settings({"JOURNEY_BACKEND": "something"})


def test_the_stable_part_of_the_prompt_is_sent_first_and_cached() -> None:
    client = FakeClient(answer({"answer": "x"}))
    model(client).ask(Request("s", "this screen", SCHEMA, images=(PNG,), prefix="journeys"))
    first, image, last = client.sent[0]["messages"][0]["content"]
    assert first == {"type": "text", "text": "journeys", "cache_control": {"type": "ephemeral"}}
    assert image["type"] == "image"
    assert last["text"] == "this screen"
