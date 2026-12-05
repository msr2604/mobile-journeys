# llm

The model, behind a small interface: one request, one answer that matches a JSON schema.

| Item | What |
|---|---|
| **Takes in** | a `Request`: instructions, a prompt, a JSON schema, and optionally screenshots |
| **Gives back** | a `Reply`: the answer as data, with tokens, time and cost |
| **Depends on** | `errors.py`, `imaging.py` |

## Use it alone

```python
from journey.llm import ClaudeCodeLLM, Request, ask_with_retry

llm = ClaudeCodeLLM("claude-opus-5-5", "medium")
reply = ask_with_retry(llm, Request(
    system="You name colours.",
    prompt="What colour is a ripe banana?",
    schema={"type": "object", "required": ["colour"], "additionalProperties": False,
            "properties": {"colour": {"type": "string"}}}))
print(reply.data["colour"], reply.cost_usd)
```

## Two ways to reach Claude

| Backend | `ClaudeCodeLLM` (default) | `AnthropicAPILLM` (opt-in) |
|---|---|---|
| Uses | Claude Code on a Claude plan | the Anthropic API, billed per call |
| Turn on | nothing | `JOURNEY_BACKEND=api` and `ANTHROPIC_API_KEY` |

Each call is boxed in: none of your settings or memory are loaded, a move of the agent
gets no tools at all, and only research may search the web, never on a blocked site.
journey never switches to the API by itself.

## Inside

`port.py` the interface · `claude_code.py` · `api.py` the two adapters ·
`search_guard.py` the hook that keeps blocked sites out of a plan call's web search
