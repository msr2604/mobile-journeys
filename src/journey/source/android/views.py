"""Android views: screens and paths from the manifest, Kotlin/Java classes and XML.

Screens: activities declared in a manifest; concrete Fragment / DialogFragment subclasses
(any depth inside the repository). Paths: screen A's code refers to screen B. The start
screen is the activity the launcher icon opens. XML layouts and menus are read for the
words they draw (`layout_words`), which no Compose destination can call its own. Compose
navigation destinations are read by `compose.py`.
"""

import re
from pathlib import Path

from journey.source import scan
from journey.source.android.resources import XML_REF
from journey.source.model import SourcePath, SourceScreen

EXTS = (".kt", ".java")
ACTIVITY_ROOTS = {"Activity", "AppCompatActivity", "ComponentActivity", "FragmentActivity",
                  "PreferenceActivity"}
FRAGMENT_ROOTS = {"Fragment", "DialogFragment", "BottomSheetDialogFragment",
                  "AppCompatDialogFragment", "PreferenceFragmentCompat", "ListFragment",
                  "PreferenceFragment"}
# The tag name is checked up to its end: `\b` alone would take `<activity-alias` for
# `<activity`, since `-` ends a word.
_ACTIVITY_TAG = re.compile(r"<activity(?=[\s/>])[^>]*?android:name\s*=\s*\"([^\"]+)\"", re.S)
# One <activity> or <activity-alias>: its attributes, then either "/>" (no body) or its
# body up to the closing tag. An activity written on one line must not swallow the next.
_LAUNCHER_BLOCK = re.compile(
    r"<(activity-alias|activity)(?=[\s/>])((?:[^>\"]|\"[^\"]*\")*?)(?:/>|>(.*?)</\1\s*>)",
    re.S)


def _manifests(root: Path) -> list[Path]:
    return [m for m in sorted(root.rglob("AndroidManifest.xml"))
            if not scan.skipped(m.relative_to(root).as_posix())]


def manifest_activities(root: Path) -> set[str]:
    names: set[str] = set()
    for manifest in _manifests(root):
        text = manifest.read_text(encoding="utf-8", errors="ignore")
        names |= {m.group(1).split(".")[-1] for m in _ACTIVITY_TAG.finditer(text)}
    return names


def launcher(root: Path) -> str:
    """The class name of the activity the launcher icon opens ("" if none is found)."""
    for manifest in _manifests(root):
        if "debug" in manifest.relative_to(root).as_posix().lower():
            continue
        text = manifest.read_text(encoding="utf-8", errors="ignore")
        for block in _LAUNCHER_BLOCK.finditer(text):
            attributes, body = block.group(2), block.group(3) or ""
            if "category.LAUNCHER" not in body:
                continue
            target = (re.search(r'targetActivity="([^"]+)"', attributes)
                      or re.search(r'android:name="([^"]+)"', attributes))
            if target:
                return target.group(1).rsplit(".", 1)[-1]
    return ""


def screens(root: Path, notes: list[str] | None = None) -> list[SourceScreen]:
    """The app's screens. `notes` collects what a person should know about the count: the
    manifest activities kept though their base class could not be followed."""
    twice: set[str] = set()
    classes = scan.index_classes(root, EXTS, twice)
    subs = scan.subclasses(classes)
    declared = manifest_activities(root)
    activity_like = scan.descendants(classes, ACTIVITY_ROOTS)
    candidates = scan.descendants(classes, ACTIVITY_ROOTS | FRAGMENT_ROOTS)
    used = scan.used_directly(root, EXTS, {n for n in candidates if subs.get(n)})
    found: dict[str, SourceScreen] = {}
    for name in candidates:
        c = classes[name]
        if name in activity_like or name in declared:
            # by ancestry, not by name ("ActivityTabFragment" is a fragment); an activity
            # that no manifest declares cannot be started, so it is not a screen
            if name in declared:
                found[name] = SourceScreen(name, "activity", c.file, c.line)
        elif not scan.is_base_class(c, subs, candidates, used):
            kind = "dialog" if "Dialog" in "".join(c.supers) + name else "fragment"
            found[name] = SourceScreen(name, kind, c.file, c.line)
    # A manifest-declared activity is a screen even when its base class comes from a
    # library (DaggerAppCompatActivity, FlutterActivity), so its chain leaves the repository
    unknown = sorted(n for n in declared - found.keys()
                     if n in classes and not classes[n].abstract)
    for name in unknown:
        c = classes[name]
        found[name] = SourceScreen(name, "activity", c.file, c.line)
    if unknown and notes is not None:
        bases = ", ".join(f"{n} ({'/'.join(classes[n].supers) or 'no base'})" for n in unknown)
        notes.append(f"{len(unknown)} manifest activities kept as screens though their "
                     f"superclass chain leaves the repository (a library base): {bases}")
    shared = scan.twice_note(twice, found)
    if shared and notes is not None:
        notes.append(shared)
    return sorted(found.values(), key=lambda s: s.name)


def paths(root: Path, found: list[SourceScreen]) -> list[SourcePath]:
    owners: dict[str, list[tuple[str, int]]] = {}
    for s in found:
        owners.setdefault(s.file, []).append((s.name, s.line))
    refs = scan.find_references(root, owners, {s.name for s in found}, EXTS)
    return [SourcePath(src, dst, sites) for (src, dst), sites in sorted(refs.items())]


# a word written out in a layout or a menu: android:text="Settings"
_XML_LITERAL = re.compile(
    r"\b\w+:(?:text|title|contentDescription|hint|summary)\s*=\s*\"([^@?\"][^\"]*)\"")


def layout_words(root: Path) -> list[str]:
    """What the XML layouts, menus and preference screens draw, in the order written: the
    resources they name (`string:name`, `array:name`) and the words they write out
    (`literal:Settings`). The resource definitions themselves (values folders) are not
    uses."""
    found: list[str] = []
    for path in scan.source_files(root, (".xml",)):
        if path.parent.name.startswith("values"):
            continue
        xml = path.read_text(encoding="utf-8", errors="ignore")
        found += [f"{m.group(1)}:{m.group(2)}" for m in XML_REF.finditer(xml)]
        found += [f"literal:{m.group(1)}" for m in _XML_LITERAL.finditer(xml)]
    return found
