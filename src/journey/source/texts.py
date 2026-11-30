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
(`%1$s`) and very short ones are left out.
"""

import html
import re
from pathlib import Path

from journey.source import compose, scan
from journey.source.model import SourceScreen

_CODE_REF = re.compile(r"\bR\.(string|array)\.(\w+)")
_XML_REF = re.compile(r"@(string|array)/(\w+)")
_XML_LITERAL = re.compile(
    r"\b\w+:(?:text|title|contentDescription|hint|summary)\s*=\s*\"([^@?\"][^\"]*)\"")
_LITERAL = re.compile(r"\"((?:[^\"\\$\n]|\\.)*)\"")
# a literal put on screen: Text("Nearby"), title = "Nearby", contentDescription = "Back"
_SHOWN_LITERAL = re.compile(
    r"(?:\bText\s*\(\s*(?:text\s*=\s*)?|\b(?:title|label|text|contentDescription|placeholder)"
    r"\s*=\s*(?:\{\s*Text\s*\(\s*)?)\"((?:[^\"\\$\n]|\\.)*)\"")
_RESOURCE = re.compile(
    r"<(string|string-array|array)\s+name=\"(\w+)\"[^>]*?(?:/>|>(.*?)</\1\s*>)", re.S)
_PREVIEW = re.compile(r"@Preview\b[^\n]*\n(?:\s*@[\w.]+(?:\([^)\n]*\))?\s*\n)*"
                      r"\s*(?:(?:private|internal|public)\s+)?fun\s+(\w+)")
_ITEM = re.compile(r"<item[^>]*>(.*?)</item>", re.S)
_PLACEHOLDER = re.compile(r"%(?:\d+\$)?[-#+ 0,(]*\d*(?:\.\d+)?[a-zA-Z%]|\{\w*\}")
# a key, an id, a colour or a pattern, not words: "home.starredStops", "arrivals_board"
_CODE_LIKE = re.compile(r"\S*[_.#:/@\\]\S*|[a-z]+[A-Z]\w*")
MIN_LENGTH = 4           # shorter words ("OK", "Map") are too likely to be drawn anywhere
CODE_EXTS = (".kt", ".java")


def normal(text: str) -> str:
    """Text as compared: case and runs of spaces do not count."""
    return " ".join(text.split()).casefold()


def _drawn(raw: str) -> str:
    """A resource value as Android draws it: tags dropped, runs of spaces made one (outside
    quotes), escapes read."""
    raw = html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()    # <b>, <xliff:g>
    quoted = len(raw) >= 2 and raw[0] == raw[-1] == '"'
    raw = raw[1:-1] if quoted else " ".join(raw.split())
    raw = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), raw)
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), raw)


class _Resources:
    """The default-language values: each string's text, each array's items. A value that
    names another (`@string/b`) is a link to it."""

    def __init__(self, root: Path) -> None:
        self.texts: dict[str, set[str]] = {}
        self.links: dict[str, set[str]] = {}
        for path in sorted(root.rglob("*.xml")):
            if path.parent.name != "values" or scan.skipped(path.relative_to(root).as_posix()):
                continue
            for m in _RESOURCE.finditer(path.read_text(encoding="utf-8", errors="ignore")):
                kind = "string" if m.group(1) == "string" else "array"
                body = m.group(3) or ""
                values = [body] if kind == "string" else _ITEM.findall(body)
                for value in values:
                    self._add(f"{kind}:{m.group(2)}", value.strip())

    def _add(self, word: str, value: str) -> None:
        ref = _XML_REF.fullmatch(value)
        if ref:
            self.links.setdefault(word, set()).add(f"{ref.group(1)}:{ref.group(2)}")
        else:
            self.texts.setdefault(word, set()).add(_drawn(value))

    def shown(self, word: str) -> set[str]:
        """What using `word` can put on screen, through links too."""
        out: set[str] = set()
        todo, seen = [word], set()
        while todo:
            w = todo.pop()
            if w in seen:
                continue
            seen.add(w)
            out |= self.texts.get(w, set())
            todo += self.links.get(w, ())
        return out


def _usable(text: str) -> bool:
    return (len(normal(text)) >= MIN_LENGTH and not _PLACEHOLDER.search(text)
            and any(ch.isalpha() for ch in text) and not _CODE_LIKE.fullmatch(text.strip()))


def _previews(f: compose._File) -> list[tuple[int, int]]:
    """The bodies of @Preview functions: code the app never runs."""
    names = set(_PREVIEW.findall(f.text))
    return [fn.body for fn in f.functions if fn.name in names]


def _closures(files: dict[str, compose._File], names: compose._Names,
              skip: dict[str, list[tuple[int, int]]]) -> dict[str, list[tuple[str, int, int]]]:
    """Who runs which code: each destination key -> its block, the bodies of the functions
    it calls, and of those they call (file, start, end). Under "" the same for code outside
    every destination (an activity, the code around the navigation graph), so what it draws
    is not taken for one destination's own. `skip` is code never run (previews)."""
    by_id: dict[int, compose._Function] = {}

    def called(rel: str, start: int, end: int, outside: list[tuple[int, int]] | None = None,
               ) -> set[int]:
        text, out = files[rel].text, set()
        for m in compose._CALL.finditer(text, start, end):
            if outside is not None and any(s <= m.start() <= e for s, e in outside):
                continue
            before = text[max(0, m.start() - 80):m.start()]
            if compose._DECLARED.search(before):
                continue
            receiver = compose._RECEIVER.search(before)
            for fn in names.lookup(rel, m.group(1), receiver.group(1) if receiver else ""):
                by_id[id(fn)] = fn
                out.add(id(fn))
        return out

    def spread(spans: list[tuple[str, int, int]], todo: set[int]) -> None:
        seen: set[int] = set()
        while todo:
            fn_id = todo.pop()
            if fn_id in seen:
                continue
            seen.add(fn_id)
            fn = by_id[fn_id]
            spans.append((fn.file, *fn.body))
            todo |= called(fn.file, *fn.body) - seen

    found: dict[str, list[tuple[str, int, int]]] = {}
    for rel, f in files.items():
        for start, end, dest in f.blocks:
            spans = found.setdefault(dest, [])
            spans.append((rel, start, end))
            spread(spans, called(rel, start, end))
    covered: dict[str, list[tuple[int, int]]] = {rel: list(skip.get(rel, ())) for rel in files}
    for spans in found.values():
        for rel, start, end in spans:
            covered[rel].append((start, end))
    outside: list[tuple[str, int, int]] = []
    roots: set[int] = set()
    for rel, f in files.items():
        roots |= called(rel, 0, len(f.text), covered[rel])
    spread(outside, roots)
    found[""] = outside
    return found


def destination_texts(root: Path) -> dict[str, list[str]]:
    """Each Compose destination (by its name in the source map) -> the words only it draws,
    sorted. A destination with none is left out."""
    files: dict[str, compose._File] = {}
    dests: dict[str, SourceScreen] = {}
    others: list[str] = []                               # Java: never a destination
    for path in scan.source_files(root, CODE_EXTS):
        text = scan.read_code(path)
        rel = path.relative_to(root).as_posix()
        if path.suffix != ".kt":
            others.append(text)
            continue
        f = files[rel] = compose._File(text, [i for i, ch in enumerate(text) if ch == "\n"])
        compose._destinations(rel, f, dests)
    if not dests:
        return {}
    for rel, f in files.items():
        compose._functions(rel, f)
    skip = {rel: _previews(f) for rel, f in files.items()}
    closures = _closures(files, compose._Names(files), skip)
    # who uses each word: the destinations whose code holds it, "" for anything else
    users: dict[str, set[str]] = {}

    def uses(text: str) -> list[tuple[int, str]]:
        found = [(m.start(), f"{m.group(1)}:{m.group(2)}") for m in _CODE_REF.finditer(text)]
        return found + [(m.start(), f"literal:{m.group(1)}") for m in _LITERAL.finditer(text)]

    for rel, f in files.items():
        spans = [(d, s, e) for d, all_spans in closures.items()
                 for r, s, e in all_spans if r == rel]
        for at, word in uses(f.text):
            if any(s <= at <= e for s, e in skip[rel]):
                continue
            holders = {d for d, s, e in spans if s <= at <= e}
            users.setdefault(word, set()).update(holders or {""})
    for text in others:
        for _, word in uses(text):
            users.setdefault(word, set()).add("")
    for path in scan.source_files(root, (".xml",)):
        if path.parent.name.startswith("values"):
            continue                                     # definitions, read below
        xml = path.read_text(encoding="utf-8", errors="ignore")
        for m in _XML_REF.finditer(xml):
            users.setdefault(f"{m.group(1)}:{m.group(2)}", set()).add("")
        for m in _XML_LITERAL.finditer(xml):            # android:text="Settings" in a layout
            users.setdefault(f"literal:{m.group(1)}", set()).add("")
    resources = _Resources(root)
    # literals count only where they are put on screen; a key or a log tag is not words
    shown_literals = {normal(_drawn(m.group(1)))
                      for text in [*others, *(f.text for f in files.values())]
                      for m in _SHOWN_LITERAL.finditer(text)}
    drawers: dict[str, set[str]] = {}                    # a word as drawn -> who draws it
    spelled: dict[str, str] = {}
    for word, holders in users.items():
        kind, name = word.split(":", 1)
        shown = {_drawn(name)} if kind == "literal" else resources.shown(word)
        for text in shown:
            drawers.setdefault(normal(text), set()).update(holders)
            if kind != "literal" or normal(text) in shown_literals:
                spelled.setdefault(normal(text), text)
    texts: dict[str, list[str]] = {}
    for key, holders in sorted(drawers.items()):
        if (key in spelled and len(holders) == 1 and "" not in holders
                and _usable(spelled[key])):
            texts.setdefault(dests[next(iter(holders))].name, []).append(spelled[key])
    return dict(sorted(texts.items()))
