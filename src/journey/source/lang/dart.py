"""Dart declarations: classes with their bodies, and functions with their bodies.

Read from text with comments blanked (journey.source.code). Brackets are matched on a copy
of the text whose strings are blanked (`mask_strings`), so a `{` inside a string, or inside
a `${...}` written in one, never opens a block.
"""

import re
from dataclasses import dataclass

from journey.source.code import ClassDef, close_of, line_of, type_name

CLASS_HEAD = re.compile(
    r"^[ \t]*((?:(?:abstract|base|final|sealed|interface|mixin)[ \t]+)*)class[ \t]+(\w+)",
    re.M)
_SUPER = re.compile(r"\b(extends|with|implements)\b")
# a name and its brackets (`name(`, `name<T>(`): a call or a declaration's head
_NAME_PAREN = re.compile(r"\b([A-Za-z_$][\w$]*)[ \t]*(?:<[^<>()\n]*(?:<[^<>()\n]*>[^<>()\n]*)*>)?"
                         r"[ \t]*\(")
# what may stand before a declared name on its line: annotations, modifiers, a return type
# (`static Future<List<int>> `)
_HEAD = re.compile(r"[ \t]*(?:@\w+(?:\([^()\n]*\))?[ \t]+)*(?:(?:static|external|late|final|"
                   r"const|override)[ \t]+)*(?:[\w$<>?,.\[\] ]*[\w$>?\]][ \t]+)?")
_GETTER = re.compile(r"\bget[ \t]+(\w+)[ \t]*(?:async[ \t]*)?(=>|\{)")
_BODY = re.compile(r"\s*(?:async\*?|sync\*)?\s*(=>|\{)")
NOT_FUNCTIONS = frozenset({"if", "for", "while", "switch", "catch", "return", "assert",
                           "super", "this", "new", "await", "throw", "else", "do", "try",
                           "yield", "case", "is", "as", "in", "print"})


@dataclass(frozen=True, slots=True)
class Span:
    """A named piece of a file: a class body or a function body, from `start` to `end`."""

    name: str
    start: int
    end: int
    at: int = -1                 # where the name is written in its declaration


def mask_strings(text: str) -> str:
    """`text` with the inside of every string literal blanked, interpolations included, so
    brackets can be matched; quotes, line breaks and every position are kept."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        if text[i] in "'\"":
            i = _blank_string(text, out, i)
        else:
            i += 1
    return "".join(out)


def _blank_string(text: str, out: list[str], i: int) -> int:
    """Blank the string that opens at `i`; return where it ends."""
    quote = text[i] * 3 if text.startswith(text[i] * 3, i) else text[i]
    raw = i > 0 and text[i - 1] == "r"
    i += len(quote)
    depth = 0
    while i < len(text):
        ch = text[i]
        if depth == 0 and text.startswith(quote, i):
            return i + len(quote)
        if depth == 0 and ch == "\n" and len(quote) == 1:
            return i
        if ch == "\\" and not raw and i + 1 < len(text):
            out[i] = " "
            if text[i + 1] != "\n":
                out[i + 1] = " "
            i += 2
            continue
        if not raw and text.startswith("${", i):
            depth += 1
        elif depth and ch == "}":
            depth -= 1
        if ch != "\n":
            out[i] = " "
        i += 1
    return i


def classes(text: str, rel: str) -> list[ClassDef]:
    """The classes declared in Dart `text`, with what they extend and mix in."""
    masked = mask_strings(text)
    found = []
    for m in CLASS_HEAD.finditer(masked):
        brace = masked.find("{", m.end())
        head = masked[m.end():brace if brace >= 0 else len(masked)]
        found.append(ClassDef(m.group(2), _supers(head), rel, line_of(text, m.start(2)),
                              abstract="abstract" in m.group(1) or "sealed" in m.group(1)))
    return found


def _supers(head: str) -> tuple[str, ...]:
    """`extends A<T> with B, C implements D` -> (A, B, C). Type parameters of the class
    itself (`<T extends X>`) are skipped first."""
    head = head.strip()
    if head.startswith("<"):
        head = head[close_of(head, 0, "<", ">") + 1:]
    parts = _SUPER.split(head)
    found: list[str] = []
    for word, names in zip(parts[1::2], parts[2::2], strict=True):
        if word != "implements":
            found += [type_name(x) for x in _top_commas(names) if x.strip()]
    return tuple(found)


def _top_commas(text: str) -> list[str]:
    parts, depth, cur = [], 0, ""
    for ch in text:
        depth += {"<": 1, ">": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return [*parts, cur]


def class_bodies(text: str) -> list[Span]:
    """Each class in `text` and its body, from `{` to `}`."""
    masked = mask_strings(text)
    found = []
    for m in CLASS_HEAD.finditer(masked):
        brace = masked.find("{", m.end())
        if brace >= 0:
            found.append(Span(m.group(2), brace, close_of(masked, brace, "{", "}"),
                              m.start(2)))
    return found



def functions(text: str) -> list[Span]:
    """Each function, method and getter declared in `text` that has a body, with that body
    (a `{ block }` or an `=> expression;`). Calls and control words are not declarations."""
    masked = mask_strings(text)
    found = []
    for m in _NAME_PAREN.finditer(masked):
        name = m.group(1)
        line_start = max(masked.rfind(c, 0, m.start()) for c in "\n;{}") + 1
        head = masked[line_start:m.start()]
        if (name in NOT_FUNCTIONS or not _HEAD.fullmatch(head)
                or NOT_FUNCTIONS & set(head.split())):
            continue
        close = close_of(masked, m.end() - 1, "(", ")")
        body = _BODY.match(masked, close + 1)
        if body is not None:
            found.append(Span(name, body.start(1), body_end(masked, body.start(1)),
                              m.start(1)))
    for m in _GETTER.finditer(masked):
        found.append(Span(m.group(1), m.start(2), body_end(masked, m.start(2)), m.start(1)))
    return found


def body_end(masked: str, at: int) -> int:
    """Where the body opening at `at` (`{` or `=>`) of masked text ends: its closing brace,
    or the end of the expression."""
    if masked[at] == "{":
        return close_of(masked, at, "{", "}")
    depth = 0
    for i in range(at + 2, len(masked)):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return i
        elif ch == ";" and depth == 0:
            return i
    return len(masked)
