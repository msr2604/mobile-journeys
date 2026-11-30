"""Reading one code file without building it: comments blanked, brackets matched, type
names read. Shared by every language parser (journey.source.lang) and every toolkit reader.
"""

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ClassDef:
    """A class (or struct, object, Objective-C interface) as declared in a file."""

    name: str
    supers: tuple[str, ...]
    file: str
    line: int
    abstract: bool = False


def strip_comments(text: str) -> str:
    """Blank out comments and keep every line number. Strings are respected, so a URL or a
    glob inside quotes is not taken for a comment."""
    out: list[str] = []
    i, n, quote = 0, len(text), ""
    while i < n:
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == quote or (ch == "\n" and quote != "`"):
                quote = ""
            i += 1
        elif ch in "'\"`":
            quote = ch
            out.append(ch)
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end < 0 else end
            out.append(" " * (end - i))
            i = end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append(re.sub(r"[^\n]", " ", text[i:end]))
            i = end
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def read_code(path: Path) -> str:
    """A file's text with its comments blanked."""
    return strip_comments(path.read_text(encoding="utf-8", errors="ignore"))


def line_of(text: str, pos: int) -> int:
    """The line number (from 1) of position `pos`."""
    return text.count("\n", 0, pos) + 1


def split_top(text: str) -> list[str]:
    """Split on commas that are not inside brackets."""
    parts, depth, cur = [], 0, ""
    for i, ch in enumerate(text):
        depth += nesting(text, i, "(<[", ")>]")
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return [*parts, cur] if cur.strip() else parts


def nesting(text: str, i: int, openers: str = "(<", closers: str = ")>") -> int:
    """+1 when text[i] opens a bracket, -1 when it closes one, else 0. The `>` of a
    function type's arrow (`(Int) -> Unit`) closes nothing."""
    ch = text[i]
    if ch in openers:
        return 1
    if ch in closers and not (ch == ">" and i > 0 and text[i - 1] == "-"):
        return -1
    return 0


def type_name(text: str) -> str:
    """The plain name of a type as written (`a.b.Base<T>(x)` -> `Base`)."""
    text = re.sub(r"[<(].*", "", text.strip(), flags=re.S)
    return text.strip().split(".")[-1].strip()


def close_of(text: str, start: int, opener: str, closer: str) -> int:
    """Where the bracket opened at (or after) `start` closes; the end of the text if never."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == opener:
            depth += 1
        elif text[i] == closer:
            depth -= 1
            if depth == 0:
                return i
    return len(text) - 1
