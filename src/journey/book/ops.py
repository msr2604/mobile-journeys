"""Changes an agent may ask for: add, update or remove a journey.

Agents answer in JSON; `JourneyOp.parse` turns that into typed, bounded data so nothing an
agent (or a web page it read) wrote reaches the book unchecked. `OPS_SCHEMA` is the JSON
schema the model is held to.
"""

from dataclasses import dataclass
from typing import Any, Literal

from journey.book.model import Evidence, clamp01

OpKind = Literal["add", "update", "remove"]

MAX_NAME = 90
MAX_TEXT = 400
MAX_STEPS = 12
MAX_STEP = 140
MAX_EVIDENCE = 6
MAX_QUOTE = 300
PLATFORMS = ("android", "ios", "both", "web", "unknown")

SOURCE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["url", "quote", "page_date", "platform"],
    "properties": {
        "url": {"type": "string"},
        "quote": {"type": "string", "description": "the exact words on that page that "
                                                   "support this journey, copied, not "
                                                   "paraphrased (one or two sentences)"},
        "page_date": {"type": "string", "description": "when the page says it was written "
                                                       "or updated (YYYY-MM-DD), or empty"},
        "platform": {"type": "string", "enum": list(PLATFORMS),
                     "description": "which app the page is about"},
    },
}

OPS_SCHEMA: dict[str, Any] = {
    "type": "array",
    "items": {
        "type": "object",
        "additionalProperties": False,
        "required": ["op", "id", "name", "goal", "steps", "needs_first", "done_when",
                     "importance", "needs_account", "reason", "sources"],
        "properties": {
            "op": {"type": "string", "enum": ["add", "update", "remove"]},
            "id": {"type": "string", "description": "the journey's id for update/remove; "
                                                    "empty for add"},
            "name": {"type": "string"},
            "goal": {"type": "string", "description": "the user problem it solves"},
            "steps": {"type": "array", "items": {"type": "string"}},
            "needs_first": {"type": "string", "description": "what has to be set or true "
                                                             "before the steps work (a "
                                                             "setting to change, something "
                                                             "that must exist); empty if "
                                                             "nothing"},
            "done_when": {"type": "string", "description": "what the user sees on screen "
                                                           "when it is done, in one sentence"},
            "importance": {"type": "number"},
            "needs_account": {"type": "boolean"},
            "reason": {"type": "string", "description": "why this change"},
            "sources": {"type": "array", "items": SOURCE_SCHEMA},
        },
    },
}


@dataclass(frozen=True, slots=True)
class JourneyOp:
    op: OpKind
    id: str = ""
    name: str = ""
    goal: str = ""
    steps: tuple[str, ...] = ()
    done_when: str = ""
    needs_first: str = ""
    importance: float | None = None
    needs_account: bool | None = None
    reason: str = ""
    evidence: tuple[Evidence, ...] = ()

    @classmethod
    def parse(cls, raw: Any) -> "JourneyOp | None":
        """A usable op, or None when the answer is malformed (dropped, never guessed)."""
        if not isinstance(raw, dict) or raw.get("op") not in ("add", "update", "remove"):
            return None
        name = _text(raw.get("name"), MAX_NAME)
        ident = _text(raw.get("id"), MAX_NAME)
        op: OpKind = raw["op"]
        if op == "add" and not name:
            return None
        if op in ("update", "remove") and not ident:
            return None
        reason = _text(raw.get("reason"), MAX_TEXT)
        evidence = tuple(e for e in (_source(s, reason) for s in _list(raw.get("sources")))
                         if e is not None)[:MAX_EVIDENCE]
        steps = tuple(s for s in (_text(x, MAX_STEP) for x in _list(raw.get("steps"))) if s)
        importance = raw.get("importance")
        account = raw.get("needs_account")
        return cls(
            op=op,
            id=ident,
            name=name,
            goal=_text(raw.get("goal"), MAX_TEXT),
            steps=steps[:MAX_STEPS],
            done_when=_text(raw.get("done_when"), MAX_TEXT),
            needs_first=_text(raw.get("needs_first"), MAX_TEXT),
            importance=clamp01(importance) if isinstance(importance, int | float) else None,
            needs_account=account if isinstance(account, bool) else None,
            reason=reason,
            evidence=evidence,
        )


def parse_ops(raw: Any) -> list[JourneyOp]:
    return [op for op in (JourneyOp.parse(x) for x in _list(raw)) if op is not None]


def _source(raw: Any, note: str) -> Evidence | None:
    """One cited page: an object with the quote, or (older form) just the address."""
    if isinstance(raw, str):
        url = _text(raw, MAX_TEXT)
        return Evidence(note=note, source=url) if url else None
    if not isinstance(raw, dict):
        return None
    url = _text(raw.get("url"), MAX_TEXT)
    if not url:
        return None
    platform = raw.get("platform")
    return Evidence(note=note, source=url, quote=_text(raw.get("quote"), MAX_QUOTE),
                    page_date=_text(raw.get("page_date"), 20),
                    platform=platform if platform in PLATFORMS else "")


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value).split())[:limit] if isinstance(value, str) else ""


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
