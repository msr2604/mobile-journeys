"""The two iOS toolkit readers, as journey.source.reader.ToolkitReader: UIKit and
SwiftUI. Both read paths and the start screen against every iOS screen, so a view
controller that opens a SwiftUI view (and back) is a path either way."""

from pathlib import Path

from journey.catalog import Platform
from journey.source.ios import references, swiftui, swiftui_code, swiftui_texts, uikit
from journey.source.model import SourcePath, SourceScreen

IOS_KINDS = ("view_controller", "swiftui")


class _IOSReader:
    """What the two share: paths, the start screen, and no words by default."""

    platform: Platform | None = Platform.IOS
    unnamed_kinds: frozenset[str] = frozenset()

    def __init__(self) -> None:
        self._swift: swiftui_code.SwiftCode | None = None

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        return references.paths(root, mine, _ios(everyone))

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        """The view the `@main` App's window shows, when it is one; else the screens the
        app's entry files refer to."""
        window = swiftui.window_root(self._code(root))
        if window in {s.name for s in _ios(everyone)}:
            return window
        return ",".join(sorted(references.entry_screens(root, _ios(everyone))))

    def _code(self, root: Path) -> swiftui_code.SwiftCode:
        """The app's Swift code, read once a reading."""
        if self._swift is None:
            self._swift = swiftui_code.read(root)
        return self._swift

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        return {}

    def same_screens(self, root: Path, everyone: list[SourceScreen]) -> dict[str, str]:
        return {}


def _ios(screens: list[SourceScreen]) -> list[SourceScreen]:
    return [s for s in screens if s.kind in IOS_KINDS]


class UIKitReader(_IOSReader):
    """Concrete view controllers."""

    toolkit = "uikit"
    code_exts: tuple[str, ...] = references.CODE_EXTS

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        return uikit.screens(root, notes)

    def same_screens(self, root: Path, everyone: list[SourceScreen]) -> dict[str, str]:
        """A SwiftUI screen and the controller declared to host it (`class A:
        UIHostingController<V>`) are one page: V -> A, the name that is kept."""
        kinds = {s.name: s.kind for s in everyone}
        same: dict[str, str] = {}
        for controller, view in sorted(uikit.hosted(root).items()):
            if kinds.get(controller) == "view_controller" and kinds.get(view) == "swiftui":
                same.setdefault(view, controller)
        return same


class SwiftUIReader(_IOSReader):
    """SwiftUI views opened as a screen, and the paths their code opens: views it makes
    and route values it hands on (swiftui.py)."""

    toolkit = "swiftui"
    code_exts: tuple[str, ...] = (".swift",)

    def __init__(self) -> None:
        super().__init__()
        self._routes = swiftui.Routes()

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        code = self._code(root)
        self._routes = swiftui.routes(code)
        found = swiftui.screens(code, self._routes)
        unshown = sorted(f"{enum}.{case}" for enum in code.route_types
                         for case in code.enums[enum]
                         if not self._routes.shows.get((enum, case))
                         and any(self._routes.shows.get((enum, c)) for c in code.enums[enum]))
        if unshown:
            notes.append(f"SwiftUI: {len(unshown)} route cases show no view the reader found "
                         f"(shown some other way, or not at all): {', '.join(unshown[:8])}")
        return found

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        """Each screen's own words. No iOS view dump names a SwiftUI view, so these are
        how a walk would tell them apart; iOS is not walked yet, so a screen without
        words of its own is not ruled out of scope (`unnamed_kinds` stays empty)."""
        return swiftui_texts.screen_texts(root, self._code(root), self._routes, mine)

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        # a route case shown by no view of its own (`Route.case`) is no type: reading
        # lines below it as its code would take the rest of its file for it
        typed = [s for s in _ios(everyone) if "." not in s.name]
        found = {(p.src, p.dst): p for p in self._outside_route_tables(
            references.paths(root, mine, typed))}
        for p in swiftui.paths(self._code(root), self._routes, mine, _ios(everyone)):
            known = found.setdefault((p.src, p.dst), SourcePath(p.src, p.dst))
            known.sites += [site for site in p.sites if site not in known.sites]
        return sorted(found.values(), key=lambda p: (p.src, p.dst))

    def _outside_route_tables(self, found: list[SourcePath]) -> list[SourcePath]:
        """The paths left once a site inside a route case's block is dropped: the view a
        `switch` over routes shows is opened by whoever pushes that route, not by the
        view that holds the switch."""
        code = self._swift
        if code is None:
            return found
        tables = [(m.file, code.files[m.file].line(m.start), code.files[m.file].line(m.end))
                  for m in code.mappings if self._routes.shows.get((m.enum, m.case))]
        kept = []
        for p in found:
            p.sites = [site for site in p.sites if not any(
                site.rpartition(":")[0] == rel and first <= int(site.rpartition(":")[2]) <= last
                for rel, first, last in tables)]
            if p.sites:
                kept.append(p)
        return kept
