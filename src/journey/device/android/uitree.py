"""Android's UiAutomator dump turned into a flat list of elements.

Four things real apps do that a naive reader gets wrong are handled here:
- a row's label often sits in a child TextView: clickable nodes take their children's text
  (and so does a node that is focusable without being a list: TalkBack stops on it as one
  item, and a focusable child inside a row is its own item, not part of the row's name)
- menu and list items say clickable="false" although tapping them works (AdapterView)
- Jetpack Compose puts a button's text beside the tappable box, not inside it: a nameless
  tappable box takes the text that lies inside its area (but never text of another layer:
  an article under a drawer's rows is not part of their names)
- a text field's hint ("Search") is what an empty field shows and what TalkBack reads. A
  native field gives it as its text; Flutter gives it apart (`hint`): it is read as the
  empty field's text too
"""

import re
import xml.etree.ElementTree as ET

from journey.platform import ANDROID
from journey.screen import Element

_EDITABLE = re.compile(r"EditText|TextField|SearchView|AutoComplete", re.I)
_ADAPTER_VIEWS = ("ListView", "GridView", "DropDownListView", "ExpandableListView")
_NUMBERS = re.compile(r"\d+")


def _bounds(raw: str) -> tuple[int, int, int, int]:
    n = [int(v) for v in _NUMBERS.findall(raw or "")[:4]]
    return (n[0], n[1], n[2], n[3]) if len(n) == 4 else (0, 0, 0, 0)


def parse(xml: str) -> list[Element]:
    """Flatten a UiAutomator XML dump into elements, in document order."""
    try:
        root = ET.fromstring(xml)  # noqa: S314
    except ET.ParseError:
        return []
    out: list[Element] = []
    owned: set[int] = set()        # text nodes whose text was given to a clickable parent

    def walk(node: ET.Element, owner: Element | None, in_list: bool, adapter: bool) -> None:
        el = None
        if node.tag == "node":
            a = node.attrib
            cls = a.get("class", "")
            el = Element(
                index=len(out), cls=cls,
                text=a.get("text", "") or (a.get("hint", "") if _EDITABLE.search(cls) else ""),
                desc=a.get("content-desc", ""), resource_id=a.get("resource-id", ""),
                package=a.get("package", ""), bounds=_bounds(a.get("bounds", "")),
                clickable=a.get("clickable") == "true",
                long_clickable=a.get("long-clickable") == "true",
                scrollable=a.get("scrollable") == "true",
                checkable=a.get("checkable") == "true", checked=a.get("checked") == "true",
                enabled=a.get("enabled", "true") == "true",
                focused=a.get("focused") == "true", focusable=a.get("focusable") == "true",
                password=a.get("password") == "true",
                selected=a.get("selected") == "true",
                editable=bool(_EDITABLE.search(cls)), in_list=in_list or adapter)
            if adapter and not el.clickable and el.enabled:
                el.clickable = True              # an item of a ListView or a menu drop-down
            out.append(el)
            if owner is not None and not _reads_itself(el):
                text = (el.text or el.desc).strip()
                if text:
                    owner.child_text.append(text)
                    owned.add(el.index)
                    el.owner = owner.index
        next_owner = el if el is not None and _reads_itself(el) else owner
        is_list = el is not None and el.scrollable
        is_adapter = el is not None and any(
            el.cls.endswith(c) or f"${c}" in el.cls for c in _ADAPTER_VIEWS)
        for child in node:
            walk(child, next_owner, in_list or is_list, is_adapter)

    walk(root, None, False, False)
    _name_by_area(out, owned)
    return out


def _reads_itself(el: Element) -> bool:
    """A screen reader stops on this node as one item and reads its children's text with
    it: it can be pressed, or it takes focus and is not a scrolling list."""
    return el.clickable or (el.focusable and not ANDROID.is_scroller(el))


def _name_by_area(elements: list[Element], owned: set[int]) -> None:
    """Give a nameless tappable box the text of plain elements lying inside it (Compose).

    Text is part of a box's name only when the two are on one layer. So a box that has a
    name from its own children takes no more (a drawer's row lying over an article), and
    a box takes no text listed before the layer the box is in: something listed between
    the two that holds the box and lies over the text (the drawer, or the page under a
    tooltip's window)."""
    tappable = [e for e in elements if (e.clickable or e.long_clickable) and e.area > 0]
    if not tappable:
        return
    nameless = {b.index for b in tappable if not b.label.strip()}

    def under_its_layer(t: Element, box: Element) -> bool:
        x1, y1, x2, y2 = box.bounds
        return any(d.contains(*t.center) and d.bounds[0] <= x1 and d.bounds[1] <= y1
                   and x2 <= d.bounds[2] and y2 <= d.bounds[3]
                   for d in elements[t.index + 1:box.index])

    too_big = max(e.area for e in elements) * 0.6     # a dialog's outside is not a button
    for t in elements:
        text = (t.text or t.desc).strip()
        if not text or t.clickable or t.index in owned or t.area <= 0:
            continue
        cx, cy = t.center
        boxes = [b for b in tappable
                 if b.package == t.package and b.area < too_big and b.contains(cx, cy)]
        if boxes:
            box = min(boxes, key=lambda b: b.area)
            if box.index in nameless and not under_its_layer(t, box):
                box.child_text.append(text)
                t.owner = box.index


def in_front(elements: list[Element], package: str) -> list[Element]:
    """Only the elements of the window in front, re-numbered from 0.

    A reader may return every window on screen (the keyboard, the status bar). Those are
    not the app: listing them would bury the app's own controls and invite taps on them.
    When nothing belongs to `package` (it is unknown, or the tree is of another window),
    the elements are returned as they are."""
    mine = [e for e in elements if e.package == package]
    if not package or not mine:
        return elements
    renumber = {element.index: index for index, element in enumerate(mine)}
    for element in mine:
        element.index = renumber[element.index]
        element.owner = renumber.get(element.owner, -1)
    return mine


def over(elements: list[Element], package: str) -> list[Element]:
    """What the windows of other packages show, when the reader returns them: a
    notification that slid in, the list of saved passwords, the keyboard's keys, the
    status bar's icons. Only what has a name or can be pressed, not a bare frame.

    These are not the app and are never listed. But a touch at such a place lands on
    them, not on the app's control underneath, so they are kept for the guard, which
    refuses it. Ask before `in_front` re-numbers. Empty when nothing belongs to `package`
    (then `in_front` returns every element, these among them)."""
    if not package or not any(e.package == package for e in elements):
        return []
    return [e for e in elements if e.package != package and e.area > 0
            and (e.label.strip() or e.clickable or e.long_clickable or e.checkable)]
