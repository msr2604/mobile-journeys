"""The React Native reader, as journey.source.reader.ToolkitReader.

Screens are route names tied to the component that draws them (`routes.py`); a path is a
call in the code a screen runs (`modules.py`: its component, what it draws, the helpers it
calls) that opens another screen; the start screen is the app's default route, the root
react-native-navigation shows, or the top navigator's first screen. Android and iOS name
no React Native screen, so each is told apart by its own words (`texts.py`).
"""

import re
from pathlib import Path

from journey.catalog import Platform
from journey.source.model import SourcePath, SourceScreen
from journey.source.react_native import modules, routes, texts
from journey.source.react_native.modules import Key, Piece

_WEB_VIEW = re.compile(r"<\s*\w*WebView\b")
_LINKING = re.compile(r"\blinking\s*=\s*\{|\bprefixes\s*:|\bLinking\s*\.\s*(?:addEventListener|"
                      r"getInitialURL)\b")
_MODAL = re.compile(r"<\s*\w*(?:Modal|Dialog)\b")
KIND = "react_native"


class ReactNativeReader:
    """React Native screens and paths, read from the app's JavaScript and TypeScript."""

    toolkit = "react-native"
    platform: Platform | None = None          # one JavaScript code base for both platforms
    code_exts: tuple[str, ...] = modules.EXTS
    unnamed_kinds = frozenset({KIND})

    def __init__(self) -> None:
        self._code: modules.Code | None = None
        self._routes: routes.Reader | None = None
        self._runs: dict[str, list[Piece]] = {}
        self._host: list[Piece] = []                 # code around the top navigators
        self._nested: dict[str, list[tuple[str, str]]] = {}   # screen -> (screen, site)
        self._start: list[str] = []

    def screens(self, root: Path, notes: list[str]) -> list[SourceScreen]:
        code = self._code = modules.read(root)
        if not code.files:
            notes.append("no JavaScript or TypeScript code found for this react-native app")
            return []
        found = self._routes = routes.Reader(code)
        found.read()
        self._keep_cases(found)
        names = sorted(found.found.screens)
        stop = {k for keys in found.found.screens.values() for k in keys}
        self._runs = {n: code.runs(found.found.screens[n], stop) for n in names}
        self._place_navigators(found, stop)
        screens = [_screen(found, n) for n in names]
        notes += self._notes(root, found)
        if not screens:
            notes.append("no react-native screen found: no React Navigation screen, "
                         "react-native-navigation component or route table this reader "
                         "reads")
        return screens

    def _keep_cases(self, found: routes.Reader) -> None:
        """A `switch` case names a screen only when some code opens that name."""
        if not found.found.cases:
            return
        opened = {name for rel in found.code.files for _, name in found.calls(rel)[1] if name}
        opened |= set(found.found.start_state)
        for name, (rel, at, keys) in found.found.cases.items():
            if name in opened and name not in found.found.screens:
                found.found.screens[name] = keys
                found.found.sites[name] = (rel, at)
                routes.navigator(found.found, rel, -2, False).screens.append(name)

    def _place_navigators(self, found: routes.Reader, stop: set[Key]) -> None:
        """Which screen draws each navigator, and the start screen: a navigator drawn by
        no screen is a top one."""
        code = found.code
        tops: list[routes.Navigator] = []
        for nav in found.found.navigators:
            if not nav.screens:
                continue
            first = nav.initial if nav.initial in nav.screens else nav.screens[0]
            opened = nav.screens if nav.tabs else [first]
            holders = [s for s, pieces in self._runs.items()
                       if any(rel == nav.rel and start <= nav.at <= end
                              for rel, start, end in pieces)]
            if not holders:
                tops.append(nav)
            site = (f"{nav.rel}:{code.files[nav.rel].line(max(nav.at, 0))}"
                    if nav.rel else "")
            for screen in holders:
                self._nested.setdefault(screen, []).extend((o, site) for o in opened)
        self._start = (list(dict.fromkeys(found.found.start_state))
                       or found.found.root_set[:1]
                       or [n.initial if n.initial in n.screens else n.screens[0] for n in tops])
        hosts = [k for nav in tops if nav.rel
                 for k in [code.owner(nav.rel, nav.at)] if k is not None]
        self._host = code.runs(hosts, stop) if hosts else []

    def paths(self, root: Path, mine: list[SourceScreen],
              everyone: list[SourceScreen]) -> list[SourcePath]:
        if self._code is None or self._routes is None:
            return []
        known = {s.name for s in mine}
        edges: dict[tuple[str, str], list[str]] = {}
        froms: list[tuple[str, list[Piece]]] = list(self._runs.items())
        froms += [(s, self._host) for s in self._start if s in known]
        for screen, pieces in froms:
            for rel, start, end in pieces:
                for at, target in self._routes.opened((rel, start, end)):
                    if target is not None and target != screen and target in known:
                        site = f"{rel}:{self._code.files[rel].line(at)}"
                        edges.setdefault((screen, target), []).append(site)
        for screen, opened in self._nested.items():
            for target, site in opened:
                if target != screen and target in known:
                    edges.setdefault((screen, target), []).append(site)
        return [SourcePath(src, dst, sorted(set(sites), key=_site_order))
                for (src, dst), sites in sorted(edges.items())]

    def start(self, root: Path, everyone: list[SourceScreen]) -> str:
        known = {s.name for s in everyone}
        return ",".join(sorted({s for s in self._start if s in known}))

    def texts(self, root: Path, mine: list[SourceScreen]) -> dict[str, list[str]]:
        if self._code is None or not mine:
            return {}
        return texts.screen_texts(root, self._code, self._runs)

    def same_screens(self, root: Path, everyone: list[SourceScreen]) -> dict[str, str]:
        return {}

    def _notes(self, root: Path, reader: routes.Reader) -> list[str]:
        """What a person should know about what was not read."""
        code, found = reader.code, reader.found
        out = []
        pieces = {p for ps in self._runs.values() for p in ps} | set(self._host)
        dynamic = sum(1 for p in pieces for _, name in reader.opened(p) if name is None)
        if dynamic:
            out.append(f"{dynamic} navigation calls in react-native screens' code name their "
                       "route at run time (a variable, a parameter, a value handed in); they "
                       "are not counted as paths")
        if found.unread:
            out.append(f"{len(found.unread)} react-native screens are drawn by a component "
                       "that is not the app's own code here (a package, or made at run time): "
                       + ", ".join(sorted(found.unread)) + "; their code is not read")
        if found.twice:
            out.append("route names declared for two different components ("
                       + ", ".join(sorted(found.twice)) + "); the first one is counted")
        if self._host:
            out.append("calls in the code around the top navigator (a side menu, a header "
                       "every screen draws) are counted as paths from the start screen")
        webs = sorted(s for s, ps in self._runs.items()
                      if any(_WEB_VIEW.search(code.files[r].masked, a, b) for r, a, b in ps))
        if webs:
            out.append(f"{len(webs)} react-native screens show a web view ("
                       + ", ".join(webs) + "); what the page inside it shows and opens is "
                       "not read")
        if any(_LINKING.search(f.masked) for f in code.files.values()):
            out.append("deep links (a linking config, Linking events) open screens from "
                       "outside the app; they are not read as paths")
        modals = sum(len(_MODAL.findall(code.files[r].masked, a, b)) for r, a, b in pieces)
        if modals:
            out.append(f"{modals} modals and dialogs are drawn inside react-native screens; "
                       "they are part of the screen that draws them, not screens of their own")
        if (root / "app" / "_layout.tsx").is_file() or (root / "app" / "_layout.js").is_file():
            out.append("Expo Router routes (the files under app/) are not read")
        return out


def _screen(found: routes.Reader, name: str) -> SourceScreen:
    """Screen `name`, placed where its component is declared, else where it is listed."""
    keys = found.found.screens[name]
    if keys:
        rel, decl = keys[0]
        f = found.code.files[rel]
        return SourceScreen(name, KIND, rel, f.line(f.decls[decl].at))
    rel, at = found.found.sites[name]
    return SourceScreen(name, KIND, rel, found.code.files[rel].line(at))


def _site_order(site: str) -> tuple[str, int]:
    rel, _, line = site.rpartition(":")
    return rel, int(line)
