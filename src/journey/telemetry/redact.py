"""Every event body is built here, from a fixed list of what may be in it.

Nothing is copied through by default: a field not on the list for its kind is dropped,
whatever it holds, and so is any value of the wrong type. Text that is allowed is scrubbed
of anything that could name a person or a machine (tokens, e-mail addresses, long numbers,
home folders) and cut short. The step log's free text (what the model thought, what the
screen said, what was tapped, the screenshots) has no place on the list and never will.
"""

import hashlib
import re
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

# Never sent, whatever a future list says: tests check that no list names one.
FORBIDDEN = frozenset({
    "thinking", "screen", "text", "tree", "target", "showing", "signature", "shot", "thumb",
    "shots", "thumbs", "png", "screenshot", "image", "outcome", "note", "prev_note", "check",
    "name", "goal", "quote", "source_url", "url", "path", "message", "examples", "fact",
    "serial", "device", "package", "bundle", "home", "root", "argv", "args"})

STR, INT, NUM, STRS, COUNTS = "str", "int", "num", "strs", "counts"
SIGNAL_ROW = MappingProxyType({"id": STR, "count": INT, "total": INT})
SOURCE_ROW = MappingProxyType({"app": STR, "platform": STR, "screens": INT, "paths": INT,
                               "screens_in_scope": INT, "paths_in_scope": INT,
                               "screens_sign_in": INT, "screens_internal": INT,
                               "screens_unlinked": INT, "screens_safety": INT,
                               "screens_unseen": INT})
SCORE_ROW = MappingProxyType({"app": STR, "platform": STR, "precision": NUM, "recall": NUM,
                              "check_accuracy": NUM, "judged": INT, "real": INT,
                              "missed": INT, "to_judge": INT})
Spec = str | Mapping[str, str]       # a type, or the fields of each row in a list of rows

ALLOWED: Mapping[str, Mapping[str, Spec]] = MappingProxyType({
    "command": MappingProxyType({"command": STR, "flags": STRS, "exit_code": INT,
                                 "duration": STR, "python": STR, "os": STR}),
    "error": MappingProxyType({"command": STR, "type": STR, "frames": STRS}),
    "run_summary": MappingProxyType({
        "command": STR, "app": STR, "platform": STR, "toolkit": STR, "ended": STR,
        "model": STR, "effort": STR, "prompt_versions": STRS, "moves": INT,
        "cost_usd": NUM, "seconds": NUM, "screen_read_median_s": NUM,
        "screen_read_p90_s": NUM, "journeys": COUNTS, "stop_reasons": COUNTS,
        "source": COUNTS, "signals": SIGNAL_ROW}),
    "score": SCORE_ROW,
    "reader_gap": MappingProxyType({"toolkit": STR, "platform": STR, "notes": INT,
                                    "screens_unseen": INT}),
    "benchmark": MappingProxyType({"sources": SOURCE_ROW, "scores": SCORE_ROW}),
})
MAX_TEXT, MAX_ITEMS = 80, 64
KEY = re.compile(r"[a-z][a-z0-9_.-]{0,39}")     # a counter's name: a word of journey's own

_SCRUB = (
    (re.compile(r"(?i)\b(bearer|basic)\s+\S+"), r"\1 [token]"),
    (re.compile(r"\b(sk|pk|rk|ghp|gho|ghs|ghu|ghr|github_pat|glpat|hf|xox[abpr]|AKIA|ASIA|"
                r"AIza)[-_A-Za-z0-9]{6,}"), "[token]"),
    (re.compile(r"(?i)\b(api[-_]?key|token|secret|password|passwd|pwd)\s*[=:]\s*\S+"),
     r"\1=[token]"),
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[email]"),
    # the whole folder name, spaces and all ("/Users/Jane Doe/x" -> "~/x")
    (re.compile(r"(?i)(/Users/|/home/|[A-Z]:\\Users\\)[^/\\\n]+"), "~"),
    (re.compile(r"\b[A-Za-z0-9+/_-]{32,}={0,2}"), "[token]"),
    # shorter random-looking runs: letters and digits mixed, 16 or more
    (re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{16,}\b"),
     "[token]"),
    (re.compile(r"\d[\d ._-]{4,}\d"), lambda m: m.group(0) if sum(
        c.isdigit() for c in m.group(0)) < 6 else "[number]"),
)


# A model's name ("claude-sonnet-4-5-20250929") is public and says which model ran: its
# date is not a long number to take out.
MODEL_NAME = re.compile(r"\b(?:claude|gpt|gemini)-[a-z0-9]+(?:[.-][a-z0-9]+)*\b")
# The label of an app that is not in the catalog (`app_label`): journey's own salted hash,
# made to be recorded. It is not a token or a long number to take out.
OWN_APP = re.compile(r"\bapp-[0-9a-f]{12}\b")
KEPT = re.compile(f"{MODEL_NAME.pattern}|{OWN_APP.pattern}")


def scrub(text: str) -> str:
    """Text with tokens, e-mail addresses, home folders and long numbers taken out (a
    model's name and an own app's label kept as they are), and cut to MAX_TEXT
    characters."""
    kept: list[str] = []

    def keep(match: re.Match[str]) -> str:
        kept.append(match.group(0))
        return f"\x00{len(kept) - 1}\x00"

    text = KEPT.sub(keep, text.replace("\x00", ""))
    for pattern, repl in _SCRUB:
        text = pattern.sub(repl, text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_TEXT]


def _value(spec: Spec, value: Any) -> Any:
    """The value as `spec` allows it, or None when it does not fit."""
    if isinstance(spec, Mapping):
        if not isinstance(value, list | tuple):
            return None
        rows = [_row(spec, item) for item in value[:MAX_ITEMS] if isinstance(item, Mapping)]
        return [r for r in rows if r]
    if spec == STR:
        return scrub(value) if isinstance(value, str) else None
    if spec == INT:
        return value if isinstance(value, int) and not isinstance(value, bool) else None
    if spec == NUM:
        ok = isinstance(value, int | float) and not isinstance(value, bool)
        return round(float(value), 4) if ok else None
    if spec == STRS:
        if not isinstance(value, list | tuple):
            return None
        return [scrub(v) for v in value[:MAX_ITEMS] if isinstance(v, str)]
    if spec == COUNTS:
        if not isinstance(value, Mapping):
            return None
        return {k: v for k, v in list(value.items())[:MAX_ITEMS]
                if isinstance(k, str) and KEY.fullmatch(k) and k not in FORBIDDEN
                and isinstance(v, int | float) and not isinstance(v, bool)}
    return None


def _row(spec: Mapping[str, Spec], data: Mapping[str, Any]) -> dict[str, Any]:
    out = {}
    for key, kind in spec.items():
        if key in data and key not in FORBIDDEN:
            value = _value(kind, data[key])
            if value is not None:
                out[key] = value
    return out


def body(kind: str, data: Mapping[str, Any]) -> dict[str, Any]:
    """The body of an event of `kind`, built only from the fields its list allows. Unknown
    kinds give an empty body."""
    spec = ALLOWED.get(kind)
    if spec is None:
        return {}
    return _row(spec, data)


def flag_names(argv: Sequence[str]) -> tuple[str, ...]:
    """The flags a command was given, by name only: `--with=reader` gives `--with`, and
    no value, path or app is ever kept."""
    names = []
    for arg in argv:
        name = arg.split("=", 1)[0]
        if re.fullmatch(r"--?[a-z][a-z-]{0,30}", name) and name not in names:
            names.append(name)
    return tuple(names)


def app_label(app_id: str, builtin: bool, salt: str) -> str:
    """How an app is named in an event: a built-in app (one anybody can look up in
    journey's catalog) by its id; any other by a hash that stays the same for this
    workspace. `salt` is a secret never recorded or sent (local.salt), so the hash
    cannot be undone by guessing app ids."""
    if builtin:
        return scrub(app_id)
    digest = hashlib.sha256(f"{salt}:{app_id}".encode()).hexdigest()
    return f"app-{digest[:12]}"
