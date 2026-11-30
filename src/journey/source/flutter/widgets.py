"""The app's Dart code as a Flutter reader needs it: widget classes and their State,
functions, and what code a screen runs.

A screen's code is its widget class, its State class (`class _XState extends State<X>`),
every widget class it builds that is not a screen of its own, and every function it calls,
and so on through what those build and call. Calls are matched by name, as no types are
read: the same file first, then the class it is called on (`Helper.open(...)`), then the one
file that declares that name. A name declared in several files is not followed.

A class is known by its file and its name. Two classes of one name in two files are two
classes, each called `folder/Name` after the folders that tell them apart
(`onboarding/SettingsPage`, `v2/SettingsPage`). A use of the name means the one declared
in the same library (the file and its `part` files), else the one the file imports
(`import`, and what an imported file `export`s). A use none of those settles is not
followed, and the name is kept in `unsettled` for the notes.
"""

import bisect
import posixpath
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
# `import 'package:app/x.dart' as y;`, `export 'x.dart';`, `part 'x.g.dart';`, `part of 'x.dart';`
_LINK = re.compile(r"^[ \t]*(import|export|part(?:\s+of)?)\s+(['\"])([^'\"\n]+)\2", re.M)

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
    """Every Dart file of the app, its classes, widgets and functions. A class is keyed by
    its id: its name, or `folder/Name` when files declare that name more than once."""

    files: dict[str, DartFile]
    classes: dict[str, ClassDef]                   # class id -> its declaration
    bodies: dict[str, list[Piece]]                 # class id -> its body
    widgets: set[str]                              # ids of the classes that are widgets
    state_of: dict[str, list[str]]                 # widget id -> its State classes' ids
    in_file: dict[tuple[str, str], list[Piece]]    # (file, function name) -> bodies
    files_of: dict[str, set[str]]                  # function name -> files declaring it
    declared: dict[str, set[int]]                  # file -> where function names are written
    ids_of: dict[str, list[str]] = field(default_factory=dict)   # class name -> its ids
    sees: dict[str, set[str]] = field(default_factory=dict)      # file -> files it can use
    unsettled: set[str] = field(default_factory=set)   # names used where it is not clear
    #                                                    which of their classes is meant
    _edges: dict[Piece, tuple[Piece, ...]] = field(default_factory=dict)

    def class_id(self, rel: str, name: str) -> str | None:
        """Which class `name` means where file `rel` uses it (the module's docstring); None
        when the app declares no class of that name, or it is not clear which one."""
        ids = self.ids_of.get(name)
        if not ids or len(ids) == 1:
            return ids[0] if ids else None
        here = [i for i in ids if self.classes[i].file == rel]
        if not here:
            seen = self.sees.get(rel, set())
            here = [i for i in ids if self.classes[i].file in seen]
        if len(here) == 1:
            return here[0]
        self.unsettled.add(name)
        return None

    def function(self, rel: str, name: str, receiver: str = "") -> list[Piece]:
        """The function bodies a call to `name` made in `rel` (on `receiver`) may mean."""
        owner = self.class_id(rel, receiver) if receiver else None
        on_class = [p for o in self.bodies.get(owner or "", ())
                    for p in self.in_file.get((o[0], name), ()) if o[1] <= p[1] <= o[2]]
        if on_class:
            return on_class
        if (rel, name) in self.in_file:
            return self.in_file[rel, name]
        homes = self.files_of.get(name, set())
        return self.in_file[next(iter(homes)), name] if len(homes) == 1 else []

    def built(self, piece: Piece) -> Iterator[tuple[int, str]]:
        """The widget classes of the app that `piece` builds (their ids), with where."""
        rel, start, end = piece
        masked = self.files[rel].masked
        for m in _BUILD.finditer(masked, start, end):
            name, named = m.group(1), m.group(2)
            if name not in self.ids_of:
                continue
            widget = self.class_id(rel, name)
            if widget in self.widgets and (not named or self.is_constructor(widget, named)):
                yield m.start(), widget

    def is_constructor(self, cls: str, named: str) -> bool:
        """Is `Cls.named(` a named constructor (or factory) of the class `cls` (an id), not
        a static call?"""
        name = self.classes[cls].name
        made = re.compile(rf"\b{re.escape(name)}\s*\.\s*{re.escape(named)}\s*\(")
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
        """A widget's own code (`widget`: its id): its class body and its State class's."""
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
    by_name: dict[str, list[ClassDef]] = {}
    for rel, f in files.items():
        for c in dart.classes(f.text, rel):
            by_name.setdefault(c.name, []).append(c)
    for name, defs in by_name.items():
        ids = _ids(name, [c.file for c in defs])
        code.ids_of[name] = ids
        code.classes.update(zip(ids, defs, strict=True))
    code.sees = _sees(files)
    for rel, f in files.items():
        _index(code, rel, f)
    # the superclass chain is read by name: through any class of that name
    chains = {name: ClassDef(name, tuple(s for c in defs for s in c.supers), defs[0].file,
                             defs[0].line) for name, defs in by_name.items()}
    widget_names = scan.descendants(chains, WIDGET_ROOTS)
    code.widgets = {i for i, c in code.classes.items()
                    if any(s in WIDGET_ROOTS or s in widget_names for s in c.supers)}
    return code


def _ids(name: str, rels: list[str]) -> list[str]:
    """The ids of the classes called `name` that `rels` declare (one a file): the name when
    one file declares it, else `folder/Name` after the fewest folders that tell the files
    apart, or after the file when they share every folder."""
    if len(rels) == 1:
        return [name]
    parts = [rel.removesuffix(".dart").split("/") for rel in rels]
    for depth in range(1, max(map(len, parts))):
        tails = ["/".join(p[-depth - 1:-1]) for p in parts]
        if all(tails) and len(set(tails)) == len(tails):
            return [f"{t}/{name}" for t in tails]
    return [f"{rel.removesuffix('.dart')}/{name}" for rel in rels]


def _sees(files: dict[str, DartFile]) -> dict[str, set[str]]:
    """Each file -> the files whose classes it can use: its library (itself, its `part`
    files, the file it is `part of`), what the library imports, and what those export."""
    links: dict[str, dict[str, set[str]]] = {}
    for rel, f in files.items():
        mine: dict[str, set[str]] = {"import": set(), "export": set(), "part": set()}
        for m in _LINK.finditer(f.text):
            target = _file_of(rel, m.group(3), files)
            if target is not None:
                mine["part" if m.group(1).startswith("part") else m.group(1)].add(target)
        links[rel] = mine

    def exported(rel: str) -> set[str]:
        out, todo = {rel}, [rel]
        while todo:
            for nxt in links[todo.pop()]["export"] - out:
                out.add(nxt)
                todo.append(nxt)
        return out

    sees: dict[str, set[str]] = {}
    for rel in files:
        library = {rel} | links[rel]["part"]
        library |= {p for lib in list(library) for p in links[lib]["part"]}
        sees[rel] = set(library)
        for lib in library:
            for target in links[lib]["import"]:
                sees[rel] |= exported(target)
    return sees


def _file_of(rel: str, uri: str, files: dict[str, DartFile]) -> str | None:
    """The app's own file an import names: `package:app/x.dart` (the package's `lib/`),
    `x.dart` or `../x.dart` (next to `rel`); None for anything else."""
    if uri.startswith("package:"):
        tail = "lib/" + uri.partition("/")[2]
        hits = [f for f in files if f == tail or f.endswith("/" + tail)]
        return hits[0] if len(hits) == 1 else None
    if ":" in uri:
        return None                                   # dart:core, http://...
    target = posixpath.normpath(posixpath.join(posixpath.dirname(rel), uri))
    return target if target in files else None


def _index(code: Code, rel: str, f: DartFile) -> None:
    for span in dart.class_bodies(f.text):
        own = [i for i in code.ids_of.get(span.name, ()) if code.classes[i].file == rel]
        for i in own[:1]:
            code.bodies.setdefault(i, []).append((rel, span.start, span.end))
    for m in _STATE.finditer(f.masked):
        state, widget = code.class_id(rel, m.group(1)), code.class_id(rel, m.group(2))
        if state is not None and widget is not None:
            code.state_of.setdefault(widget, []).append(state)
    for span in dart.functions(f.text):
        code.in_file.setdefault((rel, span.name), []).append((rel, span.start, span.end))
        code.files_of.setdefault(span.name, set()).add(rel)
        code.declared.setdefault(rel, set()).add(span.at)
