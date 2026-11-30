"""Android string resources: what `R.string.x`, `R.array.x` and `@string/x` put on screen.

The default-language values are read from res/values: each string's text, each array's
items, and a value that names another (`@string/b`) followed to it. A value is read as
Android draws it: tags dropped, runs of spaces made one (outside quotes), escapes read.
"""

import html
import re
from pathlib import Path

from journey.source import scan

CODE_REF = re.compile(r"\bR\.(string|array)\.(\w+)")       # in Kotlin or Java
XML_REF = re.compile(r"@(string|array)/(\w+)")            # in a layout or another value
_RESOURCE = re.compile(
    r"<(string|string-array|array)\s+name=\"(\w+)\"[^>]*?(?:/>|>(.*?)</\1\s*>)", re.S)
_ITEM = re.compile(r"<item[^>]*>(.*?)</item>", re.S)


def drawn(raw: str) -> str:
    """A resource value as Android draws it: tags dropped, runs of spaces made one (outside
    quotes), escapes read."""
    raw = html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()    # <b>, <xliff:g>
    quoted = len(raw) >= 2 and raw[0] == raw[-1] == '"'
    raw = raw[1:-1] if quoted else " ".join(raw.split())
    raw = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), raw)
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), raw)


def code_refs(text: str) -> list[tuple[int, str]]:
    """Where code names a resource, and which (`string:name`, `array:name`)."""
    return [(m.start(), f"{m.group(1)}:{m.group(2)}") for m in CODE_REF.finditer(text)]


class Resources:
    """The default-language values: each string's text, each array's items. A value that
    names another (`@string/b`) is a link to it."""

    def __init__(self, root: Path) -> None:
        self.texts: dict[str, set[str]] = {}
        self.links: dict[str, set[str]] = {}
        for path in sorted(root.rglob("*.xml")):
            if path.parent.name != "values" or scan.skipped(path.relative_to(root).as_posix()):
                continue
            for m in _RESOURCE.finditer(path.read_text(encoding="utf-8", errors="ignore")):
                kind = "string" if m.group(1) == "string" else "array"
                body = m.group(3) or ""
                values = [body] if kind == "string" else _ITEM.findall(body)
                for value in values:
                    self._add(f"{kind}:{m.group(2)}", value.strip())

    def _add(self, word: str, value: str) -> None:
        ref = XML_REF.fullmatch(value)
        if ref:
            self.links.setdefault(word, set()).add(f"{ref.group(1)}:{ref.group(2)}")
        else:
            self.texts.setdefault(word, set()).add(drawn(value))

    def shown(self, word: str) -> set[str]:
        """What using `word` (`string:name`) can put on screen, through links too."""
        out: set[str] = set()
        todo, seen = [word], set()
        while todo:
            w = todo.pop()
            if w in seen:
                continue
            seen.add(w)
            out |= self.texts.get(w, set())
            todo += self.links.get(w, ())
        return out
