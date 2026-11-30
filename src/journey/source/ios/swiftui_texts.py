"""The fixed words each SwiftUI screen draws, so a screen can be told apart by them.

No view dump on iOS names a SwiftUI view. What a screen draws is in its code, though (its
type, the route blocks that show it, the helper views and functions it uses: the code
swiftui.closure gives): the words in `Text("Nearby")`, `Button("Done")`, `Label("Map", ...)`,
`.navigationTitle("Settings")`, `NSLocalizedString("Nearby", comment: ...)`,
`String(localized: "Nearby")` and `LocalizedStringKey("Nearby")`. A word is shown as the
app's default-language table says (`Localizable.xcstrings`, or the `.strings` files in
`en.lproj` / `Base.lproj`), or as written when the table has no entry. Only a word that is
one screen's alone, drawn by no other screen and by no code outside the screens, is kept
(journey.source.words). Words written through a generated table (`L10n.title`) and words
with an interpolation (`"Stop \\(name)"`) are not read.
"""

import json
import re
from pathlib import Path

from journey.source import scan, words
from journey.source.ios import swiftui
from journey.source.ios.swiftui_code import SwiftCode
from journey.source.model import SourceScreen

_SHOWN = re.compile(
    r"(?:\b(?:Text|Button|Label|Toggle|Section|Link|Menu|NavigationLink|TextField|Picker|"
    r"LocalizedStringKey|LocalizedStringResource)\s*\(\s*(?:verbatim\s*:\s*)?|"
    r"\bNSLocalizedString\s*\(\s*|\bString\s*\(\s*localized\s*:\s*|"
    r"\.(?:navigationTitle|accessibilityLabel)\s*\(\s*(?:Text\s*\(\s*)?|"
    r"\b(?:title|label|message)\s*:\s*)\"((?:[^\"\\\n]|\\.)*)\"")
_STRINGS_LINE = re.compile(r"^\s*\"((?:[^\"\\]|\\.)*)\"\s*=\s*\"((?:[^\"\\]|\\.)*)\"\s*;",
                           re.M)
_LANGUAGE_DIRS = ("en.lproj", "Base.lproj")


def table(root: Path) -> dict[str, str]:
    """The app's default-language strings: key -> text."""
    found: dict[str, str] = {}
    for path in sorted(root.rglob("*.xcstrings")):
        if scan.skipped(path.relative_to(root).as_posix()):
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except ValueError:
            continue
        source = raw.get("sourceLanguage", "en")
        for k, entry in (raw.get("strings") or {}).items():
            unit = (((entry or {}).get("localizations") or {}).get(source) or {}).get(
                "stringUnit") or {}
            found.setdefault(k, unit.get("value") or k)
    for path in sorted(root.rglob("*.strings")):
        rel = path.relative_to(root).as_posix()
        if path.parent.name not in _LANGUAGE_DIRS or scan.skipped(rel):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for m in _STRINGS_LINE.finditer(text):
            found.setdefault(_unescape(m.group(1)), _unescape(m.group(2)))
    return found


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), text)


def _drawn(text: str) -> str:
    """A string as SwiftUI draws it: markdown emphasis dropped."""
    return re.sub(r"\*\*|__", "", text)


def screen_texts(root: Path, code: SwiftCode, routes: swiftui.Routes,
                 mine: list[SourceScreen]) -> dict[str, list[str]]:
    """Each SwiftUI screen of `mine` (by name) -> the words only it draws, sorted."""
    if not mine:
        return {}
    names = {s.name for s in mine}
    unique = swiftui.unique_members(code)
    blocked = swiftui.blocked_code(code, names, routes)
    holders: dict[tuple[str, int], set[str]] = {}       # (file, where) -> screens
    for s in mine:
        for span in swiftui.closure(code, s.name, routes, names, unique, blocked):
            f = code.files[span.file]
            stop = blocked.get(span.file, [])
            for m in _SHOWN.finditer(f.text, span.start, span.end):
                if not swiftui.inside_other(m.start(), span, stop):
                    holders.setdefault((span.file, m.start()), set()).add(s.name)
    strings = table(root)
    drawers: dict[str, set[str]] = {}
    spelled: dict[str, str] = {}
    for f in code.files.values():
        for m in _SHOWN.finditer(f.text):
            literal = _unescape(m.group(1))
            if "\\(" in m.group(1) or not literal.strip():
                continue
            shown = _drawn(strings.get(literal, literal))
            key = words.normal(shown)
            drawers.setdefault(key, set()).update(
                holders.get((f.rel, m.start()), {words.OUTSIDE}))
            spelled.setdefault(key, shown)
    own = words.own_words(drawers, spelled)
    return dict(sorted((name, texts) for name, texts in own.items() if name))
