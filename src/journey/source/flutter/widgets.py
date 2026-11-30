"""The app's Dart code as a Flutter reader needs it: widget classes and their State,
functions, and what code a screen runs.

A screen's code is its widget class, its State class (`class _XState extends State<X>`),
every widget class it builds that is not a screen of its own, and every function it calls,
and so on through what those build and call. Calls are matched by name, as no types are
read: the same file first, then the class it is called on (`Helper.open(...)`), then the one
file that declares that name. A name declared in several files is not followed.
"""

import bisect
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from journey.source import scan
from journey.source.code import ClassDef, read_code
from journey.source.lang import dart

EXTS = (".dart",)
WIDGET_ROOTS = {"StatelessWidget", "StatefulWidget", "ConsumerWidget", "ConsumerStatefulWidget",
                "HookWidget", "HookConsumerWidget", "StatefulHookWidget",
                "StatefulHookConsumerWidget"}
# folders and files that are not the app's own running code
_SKIP = re.compile(r"(^|/)(integration_test|test_driver|\.dart_tool)/|"
                   r"\.(g|freezed|gr|mocks)\.dart$")
_STATE = re.compile(r"\bclass\s+(\w+)\s+extends\s+\w*State\s*<\s*(\w+)\s*>")
# `Name(`, `const Name(`, `Name.named(`, `Name<T>(`; not `x.Name(`
_BUILD = re.compile(r"(?<![\w.$])(_*[A-Z]\w*)(?:\s*\.\s*([a-z_]\w*))?\s*"
                    r"(?:<[^<>()]*(?:<[^<>()]*>[^<>()]*)*>)?\s*\(")
# `name(` or `Receiver.name(` or `x.name(`
_CALL = re.compile(r"(?:\b(_*[A-Z]\w*)\s*\.\s*)?(?<![\w$])([a-z_]\w*)\s*(?:<[^<>()]*>)?\s*\(")

Piece = tuple[str, int, int]          # (file, start, end) of some code


@dataclass(slots=True)
class DartFile:
    """One Dart file: its text with comments blanked, and with strings blanked too."""

    text: str
    masked: str
    lines: list[int] = field(default_factory=list)

    def line(self, at: int) -> int:
        return bisect.bisect_right(self.lines, at) + 1


@dataclass(slots=True)
class Code:
    """Every Dart file of the app, its classes, widgets and functions."""

    files: dict[str, DartFile]
    classes: dict[str, ClassDef]
    bodies: dict[str, list[Piece]]                 # class -> its body (one a declaration)
    widgets: set[str]                              # classes that are widgets
    state_of: dict[str, list[str]]                 # widget -> its State classes
    in_file: dict[tuple[str, str], list[Piece]]    # (file, function name) -> bodies
    files_of: dict[str, set[str]]                  # function name -> files declaring it
    declared: dict[str, set[int]]                  # file -> where function names are written
    _edges: dict[Piece, tuple[Piece, ...]] = field(default_factory=dict)

    def function(self, rel: str, name: str, receiver: str = "") -> list[Piece]:
        """The function bodies a call to `name` made in `rel` (on `receiver`) may mean."""
        on_class = [p for o in self.bodies.get(receiver, ())
                    for p in self.in_file.get((o[0], name), ()) if o[1] <= p[1] <= o[2]]
        if on_class:
            return on_class
        if (rel, name) in self.in_file:
            return self.in_file[rel, name]
        homes = self.files_of.get(name, set())
        return self.in_file[next(iter(homes)), name] if len(homes) == 1 else []

    def built(self, piece: Piece) -> Iterator[tuple[int, str]]:
        """The widget classes of the app that `piece` builds, with where."""
        rel, start, end = piece
        masked = self.files[rel].masked
        for m in _BUILD.finditer(masked, start, end):
            name, named = m.group(1), m.group(2)
            if name in self.widgets and (not named or self.is_constructor(name, named)):
                yield m.start(), name

    def is_constructor(self, cls: str, named: str) -> bool:
        """Is `Cls.named(` a named constructor (or factory) of the class, not a static call?"""
        made = re.compile(rf"\b{re.escape(cls)}\s*\.\s*{re.escape(named)}\s*\(")
        return any(made.search(self.files[rel].masked, start, end)
                   for rel, start, end in self.bodies.get(cls, ()))

    def calls(self, piece: Piece) -> Iterator[Piece]:
        """The bodies of the functions `piece` calls."""
        rel, start, end = piece
        masked, heads = self.files[rel].masked, self.declared.get(rel, set())
        for m in _CALL.finditer(masked, start, end):
            if m.start(2) not in heads:
                yield from self.function(rel, m.group(2), m.group(1) or "")

    def class_code(self, widget: str) -> list[Piece]:
        """A widget's own code: its class body and its State class's. Two classes of one
        name (in two files) are read as one."""
        names = [widget, *self.state_of.get(widget, ())]
        return [p for n in names for p in self.bodies.get(n, ())]

    def runs(self, screen: str, screens: set[str]) -> list[Piece]:
        """All the code `screen` runs (see the module's docstring). Other screens are not
        entered: they are screens of their own."""
        todo = list(self.class_code(screen))
        seen: set[Piece] = set()
        while todo:
            piece = todo.pop()
            if piece in seen:
                continue
            seen.add(piece)
            todo += [p for p in self._next(piece, screens) if p not in seen]
        return sorted(seen)

    def _next(self, piece: Piece, screens: set[str]) -> tuple[Piece, ...]:
        """What `piece` builds and calls (screens left out), worked out once."""
        if piece not in self._edges:
            found = [p for _, name in self.built(piece) if name not in screens
                     for p in self.class_code(name)]
            found += list(self.calls(piece))
            self._edges[piece] = tuple(dict.fromkeys(found))
        return self._edges[piece]


def read(root: Path) -> Code:
    """The app's Dart code under `root`, indexed."""
    files: dict[str, DartFile] = {}
    for path in scan.source_files(root, EXTS):
        rel = path.relative_to(root).as_posix()
        if _SKIP.search(rel):
            continue
        text = read_code(path)
        files[rel] = DartFile(text, dart.mask_strings(text),
                              [i for i, ch in enumerate(text) if ch == "\n"])
    code = Code(files, {}, {}, set(), {}, {}, {}, {})
    for rel, f in files.items():
        _index(code, rel, f)
    code.widgets = scan.descendants(code.classes, WIDGET_ROOTS)
    return code


def _index(code: Code, rel: str, f: DartFile) -> None:
    for c in dart.classes(f.text, rel):
        code.classes.setdefault(c.name, c)
    for span in dart.class_bodies(f.text):
        code.bodies.setdefault(span.name, []).append((rel, span.start, span.end))
    for m in _STATE.finditer(f.masked):
        code.state_of.setdefault(m.group(2), []).append(m.group(1))
    for span in dart.functions(f.text):
        code.in_file.setdefault((rel, span.name), []).append((rel, span.start, span.end))
        code.files_of.setdefault(span.name, set()).add(rel)
        code.declared.setdefault(rel, set()).add(span.at)
