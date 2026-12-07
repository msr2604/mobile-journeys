"""A Claude Code PreToolUse hook that keeps blocked sites out of research's web tools.

Claude Code's permission rules can refuse a page fetch by site, but not a web search. This
hook runs before every WebSearch and WebFetch of a research call (`claude_code.py` installs
it through `--settings`) and gets the blocked sites as its arguments:

- WebSearch: the blocked sites are added to the search's own `blocked_domains`, so the
  search service leaves their pages out and the model never sees them. A search the model
  limited to some sites (`allowed_domains`) keeps only the sites that are not blocked (the
  two lists cannot be sent together); if none is left, the search is refused.
- WebFetch: a page on a blocked site is refused (the permission rules already do this; the
  hook is a second lock), and so is a copy of one: an address that names a blocked site
  in its path (`web.archive.org/web/2026/https://github.com/...`, a reader proxy), which
  the permission rules cannot see.

It reads the hook's JSON on stdin and writes its decision as JSON on stdout. Anything it
cannot read ends in exit code 2, which refuses the tool call: a broken hook never lets a
search through unfiltered. Standard library only, so it runs with `python -I`.
"""

import json
import re
import sys
from typing import Any
from urllib.parse import unquote, urlsplit

BLOCK = 2           # the exit code that makes Claude Code refuse the tool call


def host_of(text: str) -> str:
    """The bare host of a site or address: "https://Docs.GitHub.com/x" -> "docs.github.com"."""
    text = text.strip().lower()
    if "://" not in text:
        text = "//" + text
    host = urlsplit(text).hostname or ""
    return host.removeprefix("*.").strip(".")


def on_site(host: str, site: str) -> bool:
    """The host is the site or one of its subdomains."""
    return host == site or host.endswith("." + site)


def names_site(url: str, site: str) -> bool:
    """The address names `site` in its path, as a whole name (a copy of a page there). A
    query that names it (`?ref=github.com`) is no copy."""
    text = url.strip()
    path = urlsplit(text if "://" in text else "//" + text).path
    return bool(re.search(rf"(?<![\w-]){re.escape(site)}(?![\w-]|\.\w)",
                          unquote(unquote(path)).lower()))


def overlaps(a: str, b: str) -> bool:
    return on_site(a, b) or on_site(b, a)


def decide(event: dict[str, Any], blocked: list[str]) -> dict[str, Any] | None:
    """The hook's answer for one tool call, or None to let it go on unchanged."""
    tool = event.get("tool_name")
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        raise ValueError("no tool_input")
    if tool == "WebSearch":
        return search(tool_input, blocked)
    if tool == "WebFetch":
        url = str(tool_input.get("url") or "")
        host = host_of(url)
        if not host or any(on_site(host, site) or names_site(url, site) for site in blocked):
            return deny(f"{host or 'this address'} is a blocked site: research does not "
                        "read source code or app downloads")
        return None
    return None


def search(tool_input: dict[str, Any], blocked: list[str]) -> dict[str, Any]:
    updated = dict(tool_input)
    allowed = [host_of(str(d)) for d in tool_input.get("allowed_domains") or []]
    allowed = [d for d in allowed if d]
    if allowed:
        # a search limited to some sites: keep those that are clear of every blocked site
        # (a parent such as "googleusercontent.com" would let a blocked subdomain through)
        kept = [d for d in allowed if not any(overlaps(d, site) for site in blocked)]
        if not kept:
            return deny("every site this search was limited to is blocked: research does "
                        "not read source code or app downloads")
        updated["allowed_domains"] = kept
        updated.pop("blocked_domains", None)
    else:
        own = [host_of(str(d)) for d in tool_input.get("blocked_domains") or []]
        updated.pop("allowed_domains", None)
        updated["blocked_domains"] = list(dict.fromkeys([*blocked, *(d for d in own if d)]))
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow",
        "permissionDecisionReason": "blocked sites left out of the search",
        "updatedInput": updated}}


def deny(why: str) -> dict[str, Any]:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": "deny",
                                   "permissionDecisionReason": why}}


def main(argv: list[str]) -> int:
    try:
        blocked = [h for h in (host_of(a) for a in argv) if h]
        if not blocked:
            raise ValueError("no blocked sites given")
        event = json.loads(sys.stdin.read())
        if not isinstance(event, dict):
            raise ValueError("the hook input is not a JSON object")
        answer = decide(event, blocked)
    except Exception as err:            # anything unreadable refuses the call
        print(f"journey search guard: {err}", file=sys.stderr)
        return BLOCK
    if answer is not None:
        print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
