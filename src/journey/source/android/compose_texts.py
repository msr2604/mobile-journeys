"""The fixed words each Compose destination draws, so the phone can tell which one is up.

Android says which activity is in front, not which Compose destination. What a destination
draws is in its code, though: the string resources it uses (`stringResource(R.string.x)`,
`R.array.x`, read in res/values) and the words it writes out (`Text("Nearby")`,
`contentDescription = "Trajectory"`). Those are gathered from the destination's block in the
navigation graph and from every function it calls, and the functions those call, matched by
name as `compose.py` matches them.

Only the words that are one destination's alone are kept: no other destination uses them,
and no code outside the destinations does either (an activity's menu, a layout, a dialog
shown over every screen, a view model). A word reached through two resources with the same
text counts as used by both. So when one of the kept words is on the phone's screen, that
destination is showing; when none is, the screen is not known. Words with a placeholder
(`%1$s`) and very short ones are left out (journey.source.words).
"""

import re
from pathlib import Path

from journey.source import scan, words
from journey.source.android import compose, views
from journey.source.android.resources import Resources, code_refs, drawn
from journey.source.code import read_code
from journey.source.model import SourceScreen

_LITERAL = re.compile(r"\"((?:[^\"\\$\n]|\\.)*)\"")
# a literal put on screen: Text("Nearby"), title = "Nearby", contentDescription = "Back"
_SHOWN_LITERAL = re.compile(
    r"(?:\bText\s*\(\s*(?:text\s*=\s*)?|\b(?:title|label|text|contentDescription|placeholder)"
    r"\s*=\s*(?:\{\s*Text\s*\(\s*)?)\"((?:[^\"\\$\n]|\\.)*)\"")
_PREVIEW = re.compile(r"@Preview\b[^\n]*\n(?:\s*@[\w.]+(?:\([^)\n]*\))?\s*\n)*"
                      r"\s*(?:(?:private|internal|public)\s+)?fun\s+(\w+)")
CODE_EXTS = (".kt", ".java")
Spans = list[tuple[str, int, int]]


def _previews(f: compose.ComposeFile) -> list[tuple[int, int]]:
    """The bodies of @Preview functions: code the app never runs."""
    names = set(_PREVIEW.findall(f.text))
    return [fn.body for fn in f.functions if fn.name in names]


def _closures(files: dict[str, compose.ComposeFile], names: compose.Names,
              skip: dict[str, list[tuple[int, int]]]) -> dict[str, Spans]:
    """Who runs which code: each destination key -> its block, the bodies of the functions
    it calls, and of those they call (file, start, end). Under "" the same for code outside
    every destination (an activity, the code around the navigation graph), so what it draws
    is not taken for one destination's own. `skip` is code never run (previews)."""
    by_id: dict[int, compose.Function] = {}

    def called(rel: str, start: int, end: int, outside: list[tuple[int, int]] | None = None,
               ) -> set[int]:
        out = set()
        for at, fn in compose.called_functions(rel, files[rel], names, start, end):
            if outside is not None and any(s <= at <= e for s, e in outside):
                continue
            by_id[id(fn)] = fn
            out.add(id(fn))
        return out

    def spread(spans: Spans, todo: set[int]) -> None:
        seen: set[int] = set()
        while todo:
            fn_id = todo.pop()
            if fn_id in seen:
                continue
            seen.add(fn_id)
            fn = by_id[fn_id]
            spans.append((fn.file, *fn.body))
            todo |= called(fn.file, *fn.body) - seen

    found: dict[str, Spans] = {}
    for rel, f in files.items():
        for start, end, dest in f.blocks:
            spans = found.setdefault(dest, [])
            spans.append((rel, start, end))
            spread(spans, called(rel, start, end))
    covered: dict[str, list[tuple[int, int]]] = {rel: list(skip.get(rel, ())) for rel in files}
    for spans in found.values():
        for rel, start, end in spans:
            covered[rel].append((start, end))
    outside: Spans = []
    roots: set[int] = set()
    for rel, f in files.items():
        roots |= called(rel, 0, len(f.text), covered[rel])
    spread(outside, roots)
    found[words.OUTSIDE] = outside
    return found


def _uses(text: str) -> list[tuple[int, str]]:
    """Where code names a resource or writes a literal, and which (`literal:Nearby`)."""
    return code_refs(text) + [(m.start(), f"literal:{m.group(1)}")
                              for m in _LITERAL.finditer(text)]


def _read(root: Path) -> tuple[dict[str, compose.ComposeFile], dict[str, SourceScreen],
                               list[str]]:
    """The Kotlin files with their destinations, the destinations, and the Java texts."""
    files: dict[str, compose.ComposeFile] = {}
    dests: dict[str, SourceScreen] = {}
    others: list[str] = []                               # Java: never a destination
    for path in scan.source_files(root, CODE_EXTS):
        text = read_code(path)
        rel = path.relative_to(root).as_posix()
        if path.suffix != ".kt":
            others.append(text)
            continue
        f = files[rel] = compose.read_file(text)
        compose.find_destinations(rel, f, dests)
    compose.find_route_destinations(files, dests)
    return files, dests, others


def _users(root: Path, files: dict[str, compose.ComposeFile],
           others: list[str]) -> dict[str, set[str]]:
    """Who uses each word: the destinations whose code holds it, "" for anything else."""
    for rel, f in files.items():
        compose.find_functions(rel, f)
    skip = {rel: _previews(f) for rel, f in files.items()}
    closures = _closures(files, compose.Names(files), skip)
    users: dict[str, set[str]] = {}
    for rel, f in files.items():
        spans = [(d, s, e) for d, all_spans in closures.items()
                 for r, s, e in all_spans if r == rel]
        for at, word in _uses(f.text):
            if any(s <= at <= e for s, e in skip[rel]):
                continue
            holders = {d for d, s, e in spans if s <= at <= e}
            users.setdefault(word, set()).update(holders or {words.OUTSIDE})
    for text in others:
        for _, word in _uses(text):
            users.setdefault(word, set()).add(words.OUTSIDE)
    for word in views.layout_words(root):              # android:text="Settings" in a layout
        users.setdefault(word, set()).add(words.OUTSIDE)
    return users


def destination_texts(root: Path) -> dict[str, list[str]]:
    """Each Compose destination (by its name in the source map) -> the words only it draws,
    sorted. A destination with none is left out."""
    files, dests, others = _read(root)
    if not dests:
        return {}
    users = _users(root, files, others)
    resources = Resources(root)
    # literals count only where they are put on screen; a key or a log tag is not words
    shown_literals = {words.normal(drawn(m.group(1)))
                      for text in [*others, *(f.text for f in files.values())]
                      for m in _SHOWN_LITERAL.finditer(text)}
    drawers: dict[str, set[str]] = {}                    # a word as drawn -> who draws it
    spelled: dict[str, str] = {}
    for word, holders in users.items():
        kind, name = word.split(":", 1)
        shown = {drawn(name)} if kind == "literal" else resources.shown(word)
        for text in shown:
            drawers.setdefault(words.normal(text), set()).update(holders)
            if kind != "literal" or words.normal(text) in shown_literals:
                spelled.setdefault(words.normal(text), text)
    own = words.own_words(drawers, spelled)
    return dict(sorted((dests[k].name, texts) for k, texts in own.items()))
