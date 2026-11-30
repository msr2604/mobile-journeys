"""The app's JavaScript and TypeScript as a React Native reader needs it: each file's
top-level declarations, what its names mean, and what code a screen runs.

A name used in a file means the file's own top-level declaration of that name, else what
the file imports under it (`import X from './x'`, `import { a } from '../y'`,
`const z = require('./z')`), followed through the files that pass it on (`export { a }
from`, `export * from`, `export default X`). Only the app's own files are followed: a
module path starting with `.` or `..`, tried with each extension and as a folder's
`index` (`./Note` is `Note.tsx`, `Note.android.tsx`, `Note/index.ts`...; `./a.js` is also
`a.ts`, as TypeScript writes it). A package (`react-native`, `@scope/lib`) is not read.

What a screen runs is its component and every top-level declaration its code names, and
so on through what those name: the components it draws, the hooks and helpers it calls.
Other screens are not entered.
"""

import bisect
import posixpath
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from journey.source import scan
from journey.source.code import read_code
from journey.source.lang import js

EXTS = (".tsx", ".ts", ".jsx", ".js")
_VARIANTS = ("", ".native", ".android", ".ios")       # React Native's per-platform files
# not the app's running code: tests, mocks, type declarations, bundles, web-only files
_SKIP = re.compile(r"(^|/)(__tests__|__mocks__|__fixtures__|e2e)/|^(android|ios|web)/|"
                   r"\.(test|spec|stories|d|min|bundle|web)\.[jt]sx?$")
_USE = re.compile(rf"(?<![\w$.])({js.NAME})(?:\s*\??\.\s*({js.NAME}))?")
MAX_BYTES = 1_000_000          # a file this large is generated or bundled, not written

Key = tuple[str, str]          # (file, top-level name)
Piece = tuple[str, int, int]   # (file, start, end) of some code


@dataclass(slots=True)
class JsFile:
    """One file: its text with comments blanked, the same with strings blanked too, and
    what it declares, imports and exports."""

    text: str
    masked: str
    lines: list[int]
    decls: dict[str, js.Span]
    imports: dict[str, js.Import]
    exports: js.Exports

    def line(self, at: int) -> int:
        return bisect.bisect_right(self.lines, at) + 1

    def in_string(self, at: int) -> bool:
        """Is position `at` inside a string literal?"""
        return self.masked[at] != self.text[at]


@dataclass(slots=True)
class Code:
    """Every file of the app, by its path from the root."""

    files: dict[str, JsFile]
    _modules: dict[tuple[str, str], list[str]] = field(default_factory=dict)
    _names: dict[tuple[str, str, str], Key | None] = field(default_factory=dict)
    _edges: dict[Key, tuple[Key, ...]] = field(default_factory=dict)

    def piece(self, key: Key) -> Piece:
        span = self.files[key[0]].decls[key[1]]
        return key[0], span.start, span.end

    def owner(self, rel: str, at: int) -> Key | None:
        """The top-level declaration whose code holds position `at` of file `rel`."""
        for name, span in self.files[rel].decls.items():
            if span.at <= at <= span.end:
                return rel, name
        return None

    def module(self, rel: str, spec: str) -> list[str]:
        """The app's files a module path written in `rel` means (several when the app has
        a file for each platform); none for a package."""
        if (rel, spec) not in self._modules:
            self._modules[rel, spec] = self._find_module(rel, spec)
        return self._modules[rel, spec]

    def _find_module(self, rel: str, spec: str) -> list[str]:
        if not spec.startswith("."):
            return []
        base = posixpath.normpath(posixpath.join(posixpath.dirname(rel), spec))
        bases = [base] + ([base[:-len(ext)] for ext in (".js", ".jsx") if base.endswith(ext)])
        for b in bases:
            if b in self.files:
                return [b]
            for stem in (b, f"{b}/index"):
                hits = [f"{stem}{v}{e}" for v in _VARIANTS for e in EXTS
                        if f"{stem}{v}{e}" in self.files]
                if hits:
                    return hits
        return []

    def resolve(self, rel: str, name: str, member: str = "") -> Key | None:
        """The declaration `name` (or `name.member`, through a namespace import) means
        where file `rel` uses it; None when it is not the app's own."""
        cache = (rel, name, member)
        if cache not in self._names:
            self._names[cache] = None                  # a loop of re-exports ends here
            self._names[cache] = self._resolve(rel, name, member)
        return self._names[cache]

    def _resolve(self, rel: str, name: str, member: str) -> Key | None:
        f = self.files[rel]
        if name in f.decls:
            return rel, name
        bound = f.imports.get(name)
        if bound is None:
            return None
        wanted = member if bound.imported == "*" and member else bound.imported
        for target in self.module(rel, bound.module):
            found = self.exported(target, "default" if wanted == "*" else wanted)
            if found is not None:
                return found
        return None

    def exported(self, rel: str, name: str) -> Key | None:
        """The declaration file `rel` exports as `name`."""
        f = self.files[rel]
        local = f.exports.own.get(name)
        if local is not None:                      # its own, or a name it imported
            return (rel, local) if local in f.decls else self.resolve(rel, local)
        if name in f.decls and name != "default":
            return rel, name
        if name in f.exports.passed:
            module, theirs = f.exports.passed[name]
            for target in self.module(rel, module):
                found = self.exported(target, theirs)
                if found is not None:
                    return found
        for module in f.exports.whole:
            for target in self.module(rel, module):
                found = self.exported(target, name)
                if found is not None:
                    return found
        return None

    def names_in(self, piece: Piece) -> Iterator[tuple[int, Key]]:
        """The app's declarations the code in `piece` names, with where."""
        rel, start, end = piece
        for m in _USE.finditer(self.files[rel].masked, start, end):
            key = self.resolve(rel, m.group(1), m.group(2) or "")
            if key is not None and self.piece(key) != piece:
                yield m.start(), key

    def runs(self, starts: Iterable[Key], stop: set[Key]) -> list[Piece]:
        """All the code that runs from the declarations `starts` (see the module's
        docstring); the declarations in `stop` (other screens) are not entered."""
        todo = list(starts)
        seen: set[Key] = set()
        while todo:
            key = todo.pop()
            if key in seen:
                continue
            seen.add(key)
            todo += [k for k in self._next(key) if k not in seen and k not in stop]
        return sorted(self.piece(k) for k in seen)

    def _next(self, key: Key) -> tuple[Key, ...]:
        if key not in self._edges:
            self._edges[key] = tuple(dict.fromkeys(k for _, k in self.names_in(self.piece(key))))
        return self._edges[key]


def read(root: Path) -> Code:
    """The app's JavaScript and TypeScript under `root`, indexed."""
    files: dict[str, JsFile] = {}
    for path in scan.source_files(root, EXTS):
        rel = path.relative_to(root).as_posix()
        if _SKIP.search(rel) or path.stat().st_size > MAX_BYTES:
            continue
        text = read_code(path)
        masked = js.mask_strings(text)
        decls = {s.name: s for s in js.declarations(masked)}
        files[rel] = JsFile(text, masked, [i for i, ch in enumerate(text) if ch == "\n"],
                            decls, {i.local: i for i in js.imports(text)}, js.exports(text))
    return Code(files)
