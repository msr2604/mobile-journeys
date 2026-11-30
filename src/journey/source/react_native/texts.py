"""The fixed words each React Native screen draws, so the phone can tell which one is up.

Android and iOS show a React Native app as one screen; which route is up is not named.
What a screen draws is in its code: the words written out inside a text element
(`<Text>Settings</Text>`, `<Button>Save</Button>`), in a title or label
(`title: 'Settings'`, `headerTitle="..."`, `placeholder="..."`, `Alert.alert('...')`), and
the translated words it asks for (`_('Settings')`, `t('settings.title')`,
`i18n.t('settings.title')`). A key is looked up in the app's English locale file (JSON
under a `locales`, `i18n`, `translations`, `lang` or `l10n` folder, flat or nested, or a
gettext `.po` file); a key that is not there stands for itself, as gettext's English
source text does, and is kept only when it reads as words.

Only the words that are one screen's alone are kept (journey.source.words): no other
screen draws them and no code outside the screens does either.
"""

import json
import re
from pathlib import Path
from typing import Any

from journey.source import scan, words
from journey.source.code import close_of
from journey.source.react_native.modules import Code, Piece

_STRING = r"(['\"`])((?:[^'\"`\\$\n]|\\.)*)\1"
_ELEMENT = re.compile(r"<\s*(Text|Button|[A-Z]\w*(?:Text|Title|Label|Heading|Caption))\b")
_NAMED = re.compile(rf"\b(?:title|headerTitle|headerBackTitle|tabBarLabel|drawerLabel|label|"
                    rf"placeholder|accessibilityLabel|accessibilityHint|description|subtitle|"
                    rf"message|text|buttonText|emptyText)\s*[:=]\s*\{{?\s*{_STRING}")
_ALERT = re.compile(rf"\bAlert\s*\.\s*(?:alert|prompt)\s*\(\s*{_STRING}(?:\s*,\s*{_STRING})?")
_TRANSLATE = re.compile(rf"(?:\b(?:i18n|I18n|i18next|strings)\s*\.\s*t|(?<![\w$.])(?:_|t|"
                        rf"translate))\s*\(\s*{_STRING}")
_LOCALE_FILE = re.compile(r"(^|/)(locales?|i18n|translations?|lang|languages|l10n)/"
                          r"(?:.*/)?(en|en[-_][A-Z]{2})(?:\.json|\.po|/[^/]+\.json)$")
_ESCAPES = {"n": "\n", "t": "\t"}
_PO = re.compile(r'^msgid\s+"((?:[^"\\]|\\.)*)"\s*\nmsgstr\s+"((?:[^"\\]|\\.)*)"', re.M)


def english(root: Path) -> dict[str, str]:
    """The app's English words by key, from every English locale file under `root` (plain
    `en` first, then the regional ones)."""
    found: dict[str, str] = {}
    paths = [p for p in scan.source_files(root, (".json", ".po"))
             if _LOCALE_FILE.search(p.relative_to(root).as_posix())]
    for path in sorted(paths, key=lambda p: ("en." not in p.name and p.parent.name != "en",
                                             p.as_posix())):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if path.suffix == ".po":
            pairs = {_unescape(k): _unescape(v) for k, v in _PO.findall(text) if k and v}
        else:
            try:
                pairs = _flat(json.loads(text))
            except ValueError:
                continue
        for key, value in pairs.items():
            found.setdefault(key, value)
    return found


def _flat(raw: Any, prefix: str = "") -> dict[str, str]:
    """A nested JSON of words -> "a.b.c": word."""
    if isinstance(raw, str):
        return {prefix: raw} if prefix else {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        out.update(_flat(value, f"{prefix}.{key}" if prefix else str(key)))
    return out


def _unescape(text: str) -> str:
    """A string literal's escapes read: `\\n` is a line break, `\\'` a quote."""
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), text)


def _drawn(text: str, masked: str, keys: dict[str, str]) -> list[tuple[int, str]]:
    """Where a file's code draws words: (position, the word as drawn)."""
    found: list[tuple[int, str]] = []
    for m in _ELEMENT.finditer(masked):
        found += _element_words(text, masked, m.end(), m.group(1))
    for m in _NAMED.finditer(text):
        if masked[m.start()] == text[m.start()]:
            found.append((m.start(), _unescape(m.group(2))))
    for m in _ALERT.finditer(text):
        found += [(m.start(), _unescape(g)) for g in (m.group(2), m.group(4)) if g]
    for m in _TRANSLATE.finditer(text):
        if masked[m.start()] == text[m.start()]:
            key = _unescape(m.group(2))
            found.append((m.start(), keys.get(key, key)))
    return found


def _element_words(text: str, masked: str, start: int, tag: str) -> list[tuple[int, str]]:
    """The words written out between `<Tag ...>` (attributes from `start`) and `</Tag>`:
    plain JSX text, and `{'...'}` strings."""
    depth, i = 0, start
    while i < len(masked):                       # the end of the opening tag
        ch = masked[i]
        depth += 1 if ch == "{" else -1 if ch == "}" else 0
        if ch == ">" and depth == 0 and masked[i - 1] != "=":
            break
        i += 1
    if i >= len(masked) or masked[i - 1] == "/":
        return []
    close = masked.find(f"</{tag}", i)
    if close < 0:
        return []
    found: list[tuple[int, str]] = []
    at = i + 1
    while at < close:
        brace = masked.find("{", at, close)
        piece = text[at:brace if brace >= 0 else close]
        if not {"<", ">"} & set(piece) and piece.strip():   # a tag cut short: not words
            found.append((at, piece.strip()))
        if brace < 0:
            break
        end = close_of(masked, brace, "{", "}")
        literal = re.fullmatch(rf"\{{\s*{_STRING}\s*\}}", text[brace:end + 1])
        if literal:
            found.append((brace, _unescape(literal.group(2))))
        at = end + 1
    return found


def screen_texts(root: Path, code: Code, runs: dict[str, list[Piece]]) -> dict[str, list[str]]:
    """Each screen (by name) -> the words only it draws, sorted. `runs`: the code each
    screen runs. A screen with none is left out."""
    keys = english(root)
    by_file: dict[str, list[tuple[str, int, int]]] = {}
    for screen, pieces in runs.items():
        for rel, start, end in pieces:
            by_file.setdefault(rel, []).append((screen, start, end))
    drawers: dict[str, set[str]] = {}
    spelled: dict[str, str] = {}
    for rel, f in code.files.items():
        spans = by_file.get(rel, [])
        for at, raw in _drawn(f.text, f.masked, keys):
            shown = " ".join(raw.split())
            holders = {s for s, start, end in spans if start <= at <= end} or {words.OUTSIDE}
            key = words.normal(shown)
            drawers.setdefault(key, set()).update(holders)
            spelled.setdefault(key, shown)
    return dict(sorted(words.own_words(drawers, spelled).items()))
