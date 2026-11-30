"""The fixed words each Flutter screen draws, so the phone can tell which one is up.

Android and iOS show a Flutter app as one screen; which route is up is not named. What a
screen draws is in its code, though: the words it writes out (`Text('Settings')`,
`tooltip: 'Back'`) and the translated words it reads (`AppLocalizations.of(context).key`,
or `appLocalizations.key` through a variable), looked up in the app's default-language ARB
file (`l10n.yaml` says where; `lib/l10n/app_en.arb` when it does not). They are gathered
from all the code the screen runs (journey.source.flutter.widgets).

Only the words that are one screen's alone are kept (journey.source.words): no other
screen draws them and no code outside the screens does either. Words with a placeholder or
a plural (`{count}`) are left out.
"""

import json
import re
from pathlib import Path

from journey.source import words
from journey.source.flutter.widgets import Code, Piece

_SHOWN = re.compile(r"\b(?:Text|SelectableText|Tooltip|Tab)\s*\(\s*(?:\w+\s*:\s*)?"
                    r"(['\"])((?:[^'\"\\$\n]|\\.)*)\1")
_NAMED = re.compile(r"\b(?:tooltip|semanticsLabel|semanticLabel|labelText|hintText|helperText|"
                    r"message|label|title|text)\s*:\s*(['\"])((?:[^'\"\\$\n]|\\.)*)\1")
_SETTING = re.compile(r"^\s*([\w-]+)\s*:\s*['\"]?([^'\"\n#]+?)['\"]?\s*(?:#.*)?$", re.M)


def arb(root: Path) -> tuple[str, dict[str, str]]:
    """The class that reads the app's translations, and the default-language words by key."""
    settings = {}
    yaml = root / "l10n.yaml"
    if yaml.is_file():
        settings = dict(_SETTING.findall(yaml.read_text(encoding="utf-8", errors="ignore")))
    folder = root / settings.get("arb-dir", "lib/l10n")
    template = folder / settings.get("template-arb-file", "app_en.arb")
    try:
        raw = json.loads(template.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    found = {k: v for k, v in raw.items() if isinstance(v, str) and not k.startswith("@")}
    return settings.get("output-class", "AppLocalizations"), found


def _uses(text: str, owner: str, keys: dict[str, str]) -> list[tuple[int, str, str]]:
    """Where a file's code draws words: (position, the word's id, the word as drawn)."""
    owner = re.escape(owner)
    names = {"l10n"} | set(re.findall(rf"(\w+)\s*=\s*{owner}\s*\.\s*of\s*\(", text))
    names |= set(re.findall(rf"\b{owner}\??\s+(\w+)\b", text))
    holders = "|".join(sorted(map(re.escape, names)))
    reads = re.compile(rf"(?:\b{owner}\s*\.\s*of\s*\([^()]*\)|\b(?:{holders}))\s*!?\s*\.\s*(\w+)")
    found = [(m.start(), f"l10n:{m.group(1)}", keys[m.group(1)])
             for m in reads.finditer(text) if m.group(1) in keys]
    found += [(m.start(), f"literal:{m.group(2)}", re.sub(r"\\(.)", r"\1", m.group(2)))
              for rx in (_SHOWN, _NAMED) for m in rx.finditer(text)]
    return found


def screen_texts(root: Path, code: Code, runs: dict[str, list[Piece]]) -> dict[str, list[str]]:
    """Each screen (by name) -> the words only it draws, sorted. `runs`: the code each
    screen runs. A screen with none is left out."""
    owner, keys = arb(root)
    by_file: dict[str, list[tuple[str, int, int]]] = {}
    for screen, pieces in runs.items():
        for rel, start, end in pieces:
            by_file.setdefault(rel, []).append((screen, start, end))
    drawers: dict[str, set[str]] = {}
    spelled: dict[str, str] = {}
    for rel, f in code.files.items():
        spans = by_file.get(rel, [])
        for at, _, shown in _uses(f.text, owner, keys):
            holders = {s for s, start, end in spans if start <= at <= end} or {words.OUTSIDE}
            key = words.normal(shown)
            drawers.setdefault(key, set()).update(holders)
            if "{" not in shown:
                spelled.setdefault(key, shown)
    return dict(sorted(words.own_words(drawers, spelled).items()))
