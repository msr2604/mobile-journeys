"""Java class declarations: `class Name extends Base implements I { ... }`."""

import re

from journey.source.code import ClassDef, line_of, split_top, type_name

# modifiers and annotations in any order, then `class Name`; written as for Kotlin, whose
# declarations start the same way
CLASS_HEAD = re.compile(
    r"^[ \t]*((?:@[\w.:]+(?:\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*\))?[ \t]+|\w+[ \t]+)*)"
    r"(?:class|object)[ \t]+(\w+)", re.M)
ABSTRACT = re.compile(r"(?:^|[ \t])(?:abstract|sealed)[ \t]")
EXTENDS = re.compile(r"\s*(?:<[^>]*>)?\s*extends\s+([\w.<>, ]+?)(?:\s+implements|\s*\{)")


def classes(text: str, rel: str) -> list[ClassDef]:
    """The classes declared in Java `text` (comments already blanked)."""
    found = []
    for m in CLASS_HEAD.finditer(text):
        ext = EXTENDS.match(text[m.end():m.end() + 300])
        supers = tuple(type_name(x) for x in split_top(ext.group(1))) if ext else ()
        found.append(ClassDef(m.group(2), supers, rel, line_of(text, m.start(2)),
                              abstract=ABSTRACT.search(m.group(1)) is not None))
    return found
