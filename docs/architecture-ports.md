# Ports and the book

Back to [Architecture](ARCHITECTURE.md).

## 🔌 Two ports

The stages use two small interfaces and nothing else from the outside world.

| Interface | Promises | Adapters today |
|---|---|---|
| `journey_core.llm.LLM` | one structured answer per request | `ClaudeCodeLLM` (Claude plan, the default); `AnthropicAPILLM` (only with `JOURNEY_BACKEND=api`) |
| `journey_walker.device.Device` | read the screen, say which code screens show, send input | `AndroidDevice`: adb, nothing installed on the phone |

```mermaid
flowchart LR
  P[pipeline.py] -->|builds| A1[ClaudeCodeLLM or AnthropicAPILLM]
  P -->|builds| A2[AndroidDevice]
  A1 -. LLM .-> S[research · explore · modules]
  A2 -. Device .-> S
  T[tests] -->|fakes| S
```

- Only `pipeline.py` builds real adapters.
- Tests use fakes from `journey_core/testing.py`: a scripted model, a hand-moved clock, and
  a phone that is a small state machine.
- Phone settings are named by meaning (`journey_walker/device/conditions.py`). Each adapter
  knows how to set them.

**iOS is not walked yet.** Research and the source count work for iOS. Walking it needs one
new `Device` adapter. A new model provider needs one new `LLM` adapter.

## 📒 The book

`journey_core.book` holds the journey list and its rules. The rules do no I/O.

| File | Job |
|---|---|
| `journey_core/book/model.py` | frozen data: `Journey`, `Shot`, `Evidence`, `Event` |
| `journey_core/book/ops.py` | add, update, remove. Bad input is dropped, never guessed |
| `journey_core/book/book.py` | the list. Every change returns an `Event` |
| `journey_core/book/store.py` | writes `book.json` after each event, appends `events.jsonl` |

Rules kept in code, not in prompts:

- Adding a listed journey updates it instead.
- A journey that needs an account is listed, never walked.
- Nothing is deleted. A removal keeps the journey and the reason.
- A journey walked to its result cannot be removed.
- What the app showed (`app_note`) wins over what the web said.
- `book.json` is written to a new file, then renamed, so readers never see half a file.
- One writer at a time, by a lock on the app's folder. Readers need none.
