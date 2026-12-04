"""Kotlin class declarations: `class Name(...) : Base(), Other` and `object Name : Base`."""

import re

from journey.source.code import ClassDef, line_of, nesting, split_top, type_name

# modifiers and annotations in any order, then `class Name` (`@AndroidEntryPoint class X`,
# `@OptIn(Foo::class) internal class Y`); an annotation's arguments may hold one level of
# brackets
CLASS_HEAD = re.compile(
    r"^[ \t]*((?:@[\w.:]+(?:\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*\))?[ \t]+|\w+[ \t]+)*)"
    r"(?:class|object)[ \t]+(\w+)", re.M)
ABSTRACT = re.compile(r"(?:^|[ \t])(?:abstract|sealed)[ \t]")
# a constructor written on the lines after the name: `class A\n  @Inject\n  constructor(...)`
_CONSTRUCTOR = re.compile(r"\s*(?:@[\w.:]+(?:\([^()\n]*\))?\s+)*"
                          r"(?:(?:private|internal|protected|public)\s+)?constructor\b")


def classes(text: str, rel: str) -> list[ClassDef]:
    """The classes and objects declared in Kotlin `text` (comments already blanked)."""
    return [ClassDef(m.group(2), supers(text, m.end()), rel, line_of(text, m.start(2)),
                     abstract=ABSTRACT.search(m.group(1)) is not None)
            for m in CLASS_HEAD.finditer(text)]


def supers(text: str, start: int) -> tuple[str, ...]:
    """From just after `class Name`: skip generics and the constructor, read `: A(), B`."""
    i, depth = start, 0
    while i < len(text):
        ch = text[i]
        step = nesting(text, i)
        if step:
            depth += step
        elif depth == 0 and ch in "{\n" and not text[start:i].strip().endswith((",", ":")):
            if ch == "\n" and (text[i + 1:].lstrip().startswith(":")
                               or _CONSTRUCTOR.match(text, i + 1)):
                i += 1                           # the header goes on on the next line
                continue
            return ()
        elif depth == 0 and ch == ":":
            return _listed(text, i)
        i += 1
    return ()


def _listed(text: str, colon: int) -> tuple[str, ...]:
    """The supertypes listed after the `:` at `colon`, up to the body or the line's end."""
    j, inner = colon + 1, 0
    while j < len(text):
        c = text[j]
        step = nesting(text, j)
        if step:
            inner += step
        elif inner == 0 and (c == "{" or (     # `:` may end a line: read on
                c == "\n" and text[colon + 1:j].strip()
                and not text[colon + 1:j].rstrip().endswith(","))):
            break
        j += 1
    return tuple(type_name(x) for x in split_top(text[colon + 1:j]) if x.strip())
