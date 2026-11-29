"""Reading code without building it: files, comments, class declarations, references.

This is deliberately a light, regex-level reader, not a compiler front end: it needs no
toolchain, runs in seconds on a large repository, and its known blind spots (navigation
routed through helpers, a reference that is not navigation) are stated in docs/COVERAGE.md.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = re.compile(
    r"(^|/)(build|\.git|\.gradle|Pods|Carthage|node_modules|DerivedData|test|tests|Tests|"
    r"androidTest|testShared|UITests|[^/]*Tests|[^/]*UITests|Preview Content|fastlane|"
    r"scripts|docs)(/|$)")
# where a Java or Kotlin package starts: below it, a folder is part of the app's own
# package names, so "docs" or "test" there is the app's code, not a folder to skip
_PACKAGE_ROOT = re.compile(r"(^|/)(java|kotlin)/")


def skipped(relative: str) -> bool:
    """A file (by its path from the source root) that is not the app's own code: build
    output, tests, tooling. Only the folders above the package count: the package
    `com.acme.docs` is code."""
    found = _PACKAGE_ROOT.search(relative)
    return SKIP_DIRS.search(relative[:found.end()] if found else relative) is not None


_DECLARATION = re.compile(r"(.*\s)?(class|struct|interface|protocol|extension|object)\s")


@dataclass(frozen=True, slots=True)
class ClassDef:
    name: str
    supers: tuple[str, ...]
    file: str
    line: int
    abstract: bool = False


def source_files(root: Path, exts: Iterable[str]) -> list[Path]:
    wanted = tuple(exts)
    return sorted(p for p in root.rglob("*")
                  if p.suffix in wanted and p.is_file()
                  and not skipped(p.relative_to(root).as_posix()))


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
    return strip_comments(path.read_text(encoding="utf-8", errors="ignore"))


def split_top(text: str) -> list[str]:
    """Split on commas that are not inside brackets."""
    parts, depth, cur = [], 0, ""
    for i, ch in enumerate(text):
        depth += _nesting(text, i, "(<[", ")>]")
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return [*parts, cur] if cur.strip() else parts


def _nesting(text: str, i: int, openers: str = "(<", closers: str = ")>") -> int:
    """+1 when text[i] opens a bracket, -1 when it closes one, else 0. The `>` of a
    function type's arrow (`(Int) -> Unit`) closes nothing."""
    ch = text[i]
    if ch in openers:
        return 1
    if ch in closers and not (ch == ">" and i > 0 and text[i - 1] == "-"):
        return -1
    return 0


def _type_name(text: str) -> str:
    text = re.sub(r"[<(].*", "", text.strip(), flags=re.S)
    return text.strip().split(".")[-1].strip()


def _kotlin_supers(text: str, start: int) -> tuple[str, ...]:
    """From just after `class Name`: skip generics and the constructor, read `: A(), B`."""
    i, depth = start, 0
    while i < len(text):
        ch = text[i]
        step = _nesting(text, i)
        if step:
            depth += step
        elif depth == 0 and ch in "{\n" and not text[start:i].strip().endswith((",", ":")):
            if ch == "\n" and text[i + 1:].lstrip().startswith(":"):
                i += 1
                continue
            return ()
        elif depth == 0 and ch == ":":
            j, inner = i + 1, 0
            while j < len(text):
                c = text[j]
                step = _nesting(text, j)
                if step:
                    inner += step
                elif inner == 0 and (c == "{" or (     # `:` may end a line: read on
                        c == "\n" and text[i + 1:j].strip()
                        and not text[i + 1:j].rstrip().endswith(","))):
                    break
                j += 1
            return tuple(_type_name(x) for x in split_top(text[i + 1:j]) if x.strip())
        i += 1
    return ()


# modifiers and annotations in any order, then `class Name` (`@AndroidEntryPoint class X`,
# `@OptIn(Foo::class) internal class Y`); an annotation's arguments may hold one level of
# brackets
_KT_CLASS = re.compile(
    r"^[ \t]*((?:@[\w.:]+(?:\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*\))?[ \t]+|\w+[ \t]+)*)"
    r"(?:class|object)[ \t]+(\w+)", re.M)
_ABSTRACT = re.compile(r"(?:^|[ \t])(?:abstract|sealed)[ \t]")
_JAVA_EXTENDS = re.compile(r"\s*(?:<[^>]*>)?\s*extends\s+([\w.<>, ]+?)(?:\s+implements|\s*\{)")
_SWIFT_CLASS = re.compile(
    r"^[ \t]*((?:@\w+(?:\([^)]*\))?[ \t]+|\w+[ \t]+)*)(class|struct)[ \t]+(\w+)"
    r"(?:<[^>{]*>)?[ \t]*:[ \t]*([^{\n]+)", re.M)
_OBJC_CLASS = re.compile(r"@interface[ \t]+(\w+)[ \t]*:[ \t]*(\w+)")


def parse_classes(path: Path, root: Path) -> list[ClassDef]:
    text = read_code(path)
    rel = path.relative_to(root).as_posix()

    def line_of(pos: int) -> int:
        return text.count("\n", 0, pos) + 1

    found: list[ClassDef] = []
    if path.suffix in (".kt", ".java"):
        for m in _KT_CLASS.finditer(text):
            mods, name = m.group(1), m.group(2)
            if path.suffix == ".java":
                ext = _JAVA_EXTENDS.match(text[m.end():m.end() + 300])
                supers = tuple(_type_name(x) for x in split_top(ext.group(1))) if ext else ()
            else:
                supers = _kotlin_supers(text, m.end())
            found.append(ClassDef(name, supers, rel, line_of(m.start(2)),
                                  abstract=_ABSTRACT.search(mods) is not None))
    elif path.suffix == ".swift":
        for m in _SWIFT_CLASS.finditer(text):
            supers = tuple(_type_name(x) for x in split_top(m.group(4).split(" where ")[0]))
            found.append(ClassDef(m.group(3), supers, rel, line_of(m.start(3))))
    elif path.suffix in (".h", ".m"):
        found.extend(ClassDef(m.group(1), (m.group(2),), rel, line_of(m.start(1)))
                     for m in _OBJC_CLASS.finditer(text))
    return found


def index_classes(root: Path, exts: Iterable[str]) -> dict[str, ClassDef]:
    classes: dict[str, ClassDef] = {}
    for f in source_files(root, exts):
        for c in parse_classes(f, root):
            classes.setdefault(c.name, c)
    return classes


def descendants(classes: dict[str, ClassDef], roots: set[str]) -> set[str]:
    """Classes whose superclass chain (inside the repository) reaches one of `roots`."""
    memo: dict[str, bool] = {}

    def reaches(name: str, seen: frozenset[str]) -> bool:
        if name in memo:
            return memo[name]
        c = classes.get(name)
        ok = bool(c) and name not in seen and any(
            s in roots or reaches(s, seen | {name}) for s in (c.supers if c else ()))
        memo[name] = ok
        return ok

    return {n for n in classes if reaches(n, frozenset())}


def subclasses(classes: dict[str, ClassDef]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for c in classes.values():
        for s in c.supers:
            out.setdefault(s, set()).add(c.name)
    return out


def is_base_class(c: ClassDef, subs: dict[str, set[str]], screens: set[str],
                  used: set[str] | frozenset[str] = frozenset()) -> bool:
    """Abstract, named Base*/Abstract*, or only ever used as another screen's superclass.
    `used`: the classes some code uses as a thing of their own (`used_directly`). A screen
    that others extend and that is also opened itself is a screen."""
    return (c.abstract or re.match(r"(Base|Abstract)[A-Z]", c.name) is not None
            or (bool(subs.get(c.name, set()) & screens) and c.name not in used))


def used_directly(root: Path, exts: Iterable[str], names: set[str]) -> set[str]:
    """The classes among `names` that code somewhere makes itself: `Name(...)`,
    `new Name(...)`, `Name::class`, `Name.newInstance`, `Name.self`, `[Name alloc]`. Naming
    it as a superclass (`class B : Name()`) or declaring it (`class Name(...)`) is not
    making it."""
    if not names:
        return set()
    alt = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
    java = re.compile(rf"\bnew\s+({alt})\s*[(<]|\b({alt})\.(?:class|newInstance)\b")
    objc = re.compile(rf"\[\s*({alt})\s+(?:alloc|new)\b()")
    other = re.compile(rf"\b({alt})(?:\s*\(|::class\b|\.newInstance\b|\.self\b)")
    found: set[str] = set()
    for path in source_files(root, exts):
        text = read_code(path)
        if path.suffix in (".java", ".m", ".h"):
            rx = java if path.suffix == ".java" else objc
            found |= {m.group(1) or m.group(2) for m in rx.finditer(text)}
            continue
        for m in other.finditer(text):
            if m.group(0).endswith("(") and (_declared_at(text, m.start())
                                             or _in_supertypes(text, m.start())):
                continue
            found.add(m.group(1))
    return found


def _declared_at(text: str, at: int) -> bool:
    return re.search(r"\b(?:class|object|struct|fun|func|constructor)\s+$",
                     text[max(0, at - 40):at]) is not None


def _in_supertypes(text: str, at: int) -> bool:
    """Is the name at `at` in a class's list of supertypes (`class A(x: Int) : B(), Name()`)?"""
    head = text[max(0, at - 400):at]
    head = head[max(head.rfind("{"), head.rfind("}"), head.rfind(";")) + 1:]
    declared = re.search(r"\b(?:class|object)\s+\w+", head)
    if declared is None:
        return False
    rest = head[declared.end():]
    return ":" in rest and rest.count("(") == rest.count(")")


_IDENT = re.compile(r"\b[A-Z]\w+\b")


def helper_links(root: Path, exts: Iterable[str], screen_files: dict[str, str],
                 hops: int = 2) -> set[tuple[str, str]]:
    """(screen A, screen B) where A's file reaches B through up to `hops` classes that are
    not screens (an adapter, a router, an enum of tabs).

    Apps often open a screen from a helper rather than from the screen's own code, so the
    direct references alone make reachable screens look cut off. These links are coarse
    (file level) and are used only to decide whether a screen has a way in, never as paths
    to cover."""
    classes = index_classes(root, exts)
    home = {name: c.file for name, c in classes.items()}
    uses: dict[str, set[str]] = {}
    for f in source_files(root, exts):
        rel = f.relative_to(root).as_posix()
        uses[rel] = {n for n in set(_IDENT.findall(read_code(f)))
                     if n in home and home[n] != rel}
    links: set[tuple[str, str]] = set()
    for screen, start in screen_files.items():
        visited, frontier = {start}, {start}
        for _ in range(hops + 1):
            reached: set[str] = set()
            for rel in frontier:
                for name in uses.get(rel, ()):
                    if name in screen_files:
                        if name != screen:
                            links.add((screen, name))
                    elif home[name] not in visited:
                        visited.add(home[name])
                        reached.add(home[name])
            frontier = reached
    return links


def find_references(root: Path, owners_by_file: dict[str, list[tuple[str, int]]],
                    names: set[str], exts: Iterable[str]) -> dict[tuple[str, str], list[str]]:
    """(owner screen, referenced screen) -> ["file:line", ...].

    A line inside screen A's file that uses screen B as code (`B(`, `B.`, `B::`, `B.self`)
    outside imports and declarations is taken as "A can open B". `owners_by_file` maps a
    file to the screens declared in it as (name, line)."""
    if not names:
        return {}
    wanted = tuple(exts)
    ref = re.compile(r"\b(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True))
                     + r")\b\s*(\(|\.|::|\.self|\s+alloc\]|\s*\*)")
    found: dict[tuple[str, str], list[str]] = {}
    for rel, owners in owners_by_file.items():
        path = root / rel
        if not path.exists() or path.suffix not in wanted:
            continue
        ordered = sorted(owners, key=lambda o: o[1])
        for number, line in enumerate(read_code(path).splitlines(), 1):
            stripped = line.strip()
            if (not stripped or stripped.startswith(("import ", "#import", "@class", "package "))
                    or _DECLARATION.match(stripped)):
                continue
            for m in ref.finditer(line):
                owner = ordered[0][0]
                for name, declared_at in ordered:      # nearest declaration above the line
                    if declared_at <= number:
                        owner = name
                dst = m.group(1)
                if dst != owner:
                    found.setdefault((owner, dst), []).append(f"{rel}:{number}")
    return found
