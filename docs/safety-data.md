# The model call and the source check

Back to [Safety](SAFETY.md). For everything journey sends and keeps, see
[What leaves your machine](what-leaves-your-machine.md). This page has the detail of two
parts of it.

| Part | Takes | Can reach |
|---|---|---|
| a model call | a prompt, maybe screenshots | the model provider; for research, web search and fetch |
| the source check | the pages research cited | those public pages only, read-only |

## 🤖 The model call

Each call is boxed in (`journey_core/llm/claude_code.py`, in mobile-journey-core):

- None of your Claude Code settings, hooks, plugins, MCP servers, CLAUDE.md or memory.
- Only the tools the call needs. A call that looks at the phone has none.
- API keys and tokens are removed from its environment.
- Research gets web search and fetch only.
- Source-code hosts, app-binary sites and the app's repository hosts are blocked, with
  their subdomains. On the API, by `blocked_domains`. On the Claude plan, by a hook of
  journey's own (`journey_core/llm/search_guard.py`).
- The hook fails closed. journey will not research with a Claude Code older than 2.1.295.

## 🌐 The source check

After research, journey opens the pages research cited, to find the quoted words
(`journey_finder/sources.py`, in mobile-journey-finder).

- Public http(s) only. Local and private addresses are refused.
- robots.txt is respected. A site that will not show it is not read.
- A size cap, and 45 seconds for a page as a whole.
- At most five redirects, each held to the same rules.
- Pages on blocked hosts are never opened, and marked "blocked".
- The user agent names the tool: `journey-finder/<version> (source check)`.
