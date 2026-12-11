# What leaves your machine

What journey sends, where, and what it keeps on disk. Checked against the code.

```mermaid
flowchart LR
    J["journey<br/>on your computer"] -->|prompts, screenshots| A["Anthropic<br/>Claude Code or the API"]
    J -->|cited pages| W["public web pages"]
    J -->|git clone| G["the app's repository"]
    J -.->|only if you set it up| T["your OpenTelemetry<br/>collector"]
```

## 📤 What is sent

| To | What | When |
|---|---|---|
| Anthropic, through `claude` and your own login (default) | prompts, the journey list, screenshots (shrunk to 1,200 px), the screen's text | research, every move, the second look, modules that use a model, lessons |
| Anthropic API, with your key (`JOURNEY_BACKEND=api`) | the same | the same |
| the web, through the model's search and fetch tools | search words and page addresses | research |
| each page a journey cites | a page request, as `journey-finder/VERSION (source check)` | the quote check |
| the app's own servers | whatever the app sends while it is walked | every walk |
| the app's git host | a `git clone`, with your own git sign-in | counting screens |
| your OpenTelemetry endpoint | counters and run summaries | only if you set it up ([Telemetry](TELEMETRY.md)) |

## 🚫 What is not sent

- **Your source code.** It is read locally. The model never sees it.
- **Your keys.** Variables that hold a secret are removed before `claude` starts.
- **Your settings.** A `claude` call loads none of your settings, hooks, plugins or memory.
- **The dashboard.** `journey serve` answers on 127.0.0.1 only.

The quote check opens only public addresses, respects `robots.txt`, and caps size and time.
journey sends nothing to an app store.

## 💾 What is written to disk

Everything goes into the `workspace` folder ([Files](files.md)): the journey list, every
screenshot, every move with the agent's reasoning, source checkouts, and telemetry events.
Screenshots show whatever the app showed. Delete the folder to remove it all.
