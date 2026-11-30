"""Swift class and struct declarations: `final class Name: Base, Protocol { ... }`."""

import re

from journey.source.code import ClassDef, line_of, split_top, type_name

CLASS_HEAD = re.compile(
    r"^[ \t]*((?:@\w+(?:\([^)]*\))?[ \t]+|\w+[ \t]+)*)(class|struct)[ \t]+(\w+)"
    r"(?:<[^>{]*>)?[ \t]*:[ \t]*([^{\n]+)", re.M)


def classes(text: str, rel: str) -> list[ClassDef]:
    """The classes and structs declared in Swift `text` that name a base or a protocol."""
    return [ClassDef(m.group(3),
                     tuple(type_name(x) for x in split_top(m.group(4).split(" where ")[0])),
                     rel, line_of(text, m.start(3)))
            for m in CLASS_HEAD.finditer(text)]
