"""React Native screens, the calls that open them, and the screen the app starts on.

A screen is a route name tied to the component that draws it, in any of these tables:

- React Navigation, written as elements: `<Stack.Screen name="Home" component={Home} />`
  (`getComponent={() => require('./Home').default}`, or a child `{() => <Home />}`), in a
  `<Stack.Navigator initialRouteName="Home">`.
- React Navigation, written as objects: `createStackNavigator({ Home: HomeScreen })`, a
  `screens: { ... }` config, and any `Name: { screen: Component }` table (an app's own
  navigation keeps its screens in one too).
- react-native-navigation: `Navigation.registerComponent('Home', () => Home)`.
- An app's own `switch` over a route name (`case 'Home': return <Home />`), counted only
  when the code opens that name somewhere: a `case` alone says nothing.

A route name is written out, or a constant (`'Home'`, `HOME`, `Routes.Home`) that the app
sets once to a string. A call opens a screen when it hands a route name to a navigation
call (`navigation.navigate('Home')`, `push`, `replace`, `jumpTo`, an app's own `go`...) or
puts it in an action or parameter (`{ routeName: 'Home' }`, `{ screen: 'Home' }`,
`routes: [{ name: 'Home' }]`).

A navigator drawn inside a screen opens its screens from that one: all of them for tabs
and drawers, its first one for a stack. Code around the app's top navigator (a side menu,
a header drawn for every screen) opens its screens from the start screen.
"""

import bisect
import re
from dataclasses import dataclass, field

from journey.source.code import close_of
from journey.source.lang import js
from journey.source.react_native.modules import Code, Key, Piece

_ARG = (r"(?:(?P<q>['\"`])(?P<lit>[^'\"`\n$]+)(?P=q)|"
        r"(?P<ref>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?))")
_JSX_SCREEN = re.compile(r"<\s*([\w$]+)\.Screen\b")
_JSX_NAME = re.compile(rf"\bname\s*=\s*\{{?\s*{_ARG}")
_JSX_COMPONENT = re.compile(r"\b(?:component|getComponent)\s*=\s*\{")
_SCREEN_ENTRY = re.compile(r"(?:^|[{,\s])(['\"]?)([\w$]+)\1\s*:\s*\{\s*screen\s*:\s*(?!['\"`])")
_CREATE = re.compile(r"\bcreate(\w*)Navigator\s*\(\s*\{")
_CREATE_VAR = re.compile(r"\b([\w$]+)\s*=\s*create(\w*)Navigator\s*(?:<[^<>()]*>)?\s*\(")
_SCREENS_KEY = re.compile(r"\bscreens\s*:\s*\{")
_REGISTER = re.compile(rf"\bNavigation\s*\.\s*registerComponent\w*\s*\(\s*{_ARG}\s*,")
_SET_ROOT = re.compile(r"\bNavigation\s*\.\s*setRoot\s*\(")
_CASE = re.compile(rf"\bcase\s+{_ARG}\s*:")
_CASE_END = re.compile(r"\bcase\b|\bdefault\s*:")
_DRAWN = re.compile(r"<\s*([A-Z][\w$]*)|\breturn\s+([A-Z][\w$]*)\b|"
                    r"\bcomponent\s*[:=]\s*\{?\s*([A-Z][\w$]*)")
_INITIAL = re.compile(rf"\binitialRouteName\s*[:=]\s*\{{?\s*{_ARG}")
_REQUIRE = re.compile(r"\b(?:require|import)\s*\(\s*(['\"])([^'\"\n]+)\1\s*\)"
                      r"(?:\s*\.\s*([\w$]+))?")
# a call that hands on a route name, and the names that say "navigation" on their own
_CALL = re.compile(rf"(?<![\w$])(?:([\w$]+)\s*\??\.\s*)?(navigate|push|replace|jumpTo|popTo|"
                   rf"navigateTo|goTo|go|reset|navigateDeprecated)\s*\(\s*(?:{_ARG})?")
_NAV_CALLS = {"navigate", "navigateTo", "goTo", "jumpTo", "popTo", "navigateDeprecated"}
_NAV_RECEIVER = re.compile(r"(?i)nav|router")
_PARAM = re.compile(rf"\b(?:routeName|screen)\s*[:=]\s*\{{?\s*{_ARG}")
_NAME = re.compile(rf"\bname\s*:\s*{_ARG}")
_NAME_CONTEXT = re.compile(r"(?:\broutes\s*:\s*\[|\bcomponent\s*:|\b(?:navigate|push|replace)"
                           r"\s*\()\s*\{[^{}]*$")
# the name of the state the app starts in: `DEFAULT_ROUTE`, `defaultState`, `initialState`
_DEFAULT_STATE = re.compile(r"(?i)(?:default|initial).*(?:route|state)|(?:route|state).*"
                            r"(?:default|initial)")
_ROUTE_NAME = re.compile(rf"\brouteName\s*:\s*{_ARG}")
_TABS = re.compile(r"Tab|Drawer")
_DIRECT = re.compile(r"(['\"])([^'\"\n]+)\1")


@dataclass(slots=True)
class Navigator:
    """One table of screens: where it is, its screens in order, and how it shows them."""

    rel: str
    at: int
    tabs: bool                         # a tab bar or a drawer: every screen is one tap away
    screens: list[str] = field(default_factory=list)
    initial: str = ""


@dataclass(slots=True)
class Found:
    screens: dict[str, list[Key]] = field(default_factory=dict)   # name -> its component
    sites: dict[str, tuple[str, int]] = field(default_factory=dict)   # name -> (file, pos)
    navigators: list[Navigator] = field(default_factory=list)
    cases: dict[str, tuple[str, int, list[Key]]] = field(default_factory=dict)
    start_state: list[str] = field(default_factory=list)     # the app's default route
    root_set: list[str] = field(default_factory=list)        # react-native-navigation root
    twice: set[str] = field(default_factory=set)             # names declared for two
    #                                                          different components
    unread: set[str] = field(default_factory=set)            # screens whose component is
    #                                                          not the app's own code


class Reader:
    """Reads the tables, the calls and the start screen of the app's code."""

    def __init__(self, code: Code) -> None:
        self.code = code
        self.found = Found()
        self.constants = _constants(code)
        self.tab_vars = {m.group(1) for f in code.files.values()
                         for m in _CREATE_VAR.finditer(f.masked) if _TABS.search(m.group(2))}
        self._calls: dict[str, tuple[list[int], list[tuple[int, str | None]]]] = {}

    # route names ---------------------------------------------------------------------

    def value(self, m: re.Match[str]) -> str | None:
        """The route name an `_ARG` match writes: a string, or a constant set once to
        one."""
        literal, ref = m.group("lit"), m.group("ref")
        if literal is not None:
            return literal
        if ref is None:
            return None
        owner, _, key = ref.rpartition(".")
        values = self.constants.get((owner, key), set())
        return next(iter(values)) if len(values) == 1 else None

    # screens -------------------------------------------------------------------------

    def read(self) -> None:
        for rel, f in self.code.files.items():
            self._jsx(rel)
            self._objects(rel)
            for m in _REGISTER.finditer(f.text):
                name = self.value(m)
                if name and not f.in_string(m.start()):
                    end = js.statement_end(f.masked, m.end())
                    self._add(navigator(self.found, "", -1, False), name, rel, m.start(),
                              (m.end(), end))
            for m in _CASE.finditer(f.text):
                name = self.value(m)
                if name is None or f.in_string(m.start()):
                    continue
                nxt = _CASE_END.search(f.masked, m.end())
                end = min(nxt.start() if nxt else len(f.masked),
                          js.statement_end(f.masked, m.end()) + 1)
                drawn = _DRAWN.search(f.masked, m.end(), end)
                if drawn:
                    at = drawn.start(drawn.lastindex or 1)
                    keys = self._components(rel, at, drawn.end())
                    if keys:
                        self.found.cases.setdefault(name, (rel, m.start(), keys))
        self._start_state()

    def _jsx(self, rel: str) -> None:
        f = self.code.files[rel]
        initial = {m.group(1): m for m in re.finditer(r"<\s*([\w$]+)\.Navigator\b", f.masked)}
        for m in _JSX_SCREEN.finditer(f.masked):
            tag_end = _tag_end(f.masked, m.end())
            attrs = (m.end(), tag_end)
            named = _JSX_NAME.search(f.text, *attrs)
            name = self.value(named) if named else None
            if name is None:
                continue
            comp = _JSX_COMPONENT.search(f.masked, *attrs)
            if comp:
                start = comp.end() - 1
                where = (start, close_of(f.masked, start, "{", "}"))
            elif f.masked[tag_end - 1] != "/":
                close = f.masked.find(f"</{m.group(1)}.Screen", tag_end)
                where = (tag_end, close if close >= 0 else tag_end)
            else:
                where = (tag_end, tag_end)
            nav_tag = initial.get(m.group(1))
            nav = navigator(self.found, rel, nav_tag.start() if nav_tag else m.start(),
                             m.group(1) in self.tab_vars)
            if nav_tag is not None and not nav.initial:
                head = _INITIAL.search(f.text, nav_tag.end(), _tag_end(f.masked, nav_tag.end()))
                nav.initial = (self.value(head) or "") if head else ""
            self._add(nav, name, rel, m.start(), where)

    def _objects(self, rel: str) -> None:
        f = self.code.files[rel]
        for m in _SCREEN_ENTRY.finditer(f.text):
            if f.in_string(m.start(2)):
                continue
            table = _enclosing(f.masked, m.start(2))
            created = _CREATE.search(f.masked, max(0, table - 60), table + 1)
            tabs = bool(created and created.end() == table + 1 and _TABS.search(created.group(1)))
            nav = navigator(self.found, rel, table, tabs)
            self._initial(nav, rel, table)
            self._add(nav, m.group(2), rel, m.start(2), (m.end(), _value_end(f.masked, m.end())))
        for m in _CREATE.finditer(f.masked):
            table = argument = m.end() - 1
            inner = _SCREENS_KEY.search(f.masked, table, close_of(f.masked, table, "{", "}"))
            if inner and _enclosing(f.masked, inner.start()) == table:
                table = inner.end() - 1
            nav = navigator(self.found, rel, table, bool(_TABS.search(m.group(1))))
            self._initial(nav, rel, argument)
            for key, start, end in _entries(f.text, f.masked, table):
                if not f.masked[start:end].lstrip().startswith("{"):
                    self._add(nav, key, rel, start, (start, end))

    def _initial(self, nav: Navigator, rel: str, brace: int) -> None:
        """The `initialRouteName` of a navigator whose table (opening at `brace`) is handed
        to a call: `create...Navigator(routes, { initialRouteName })`."""
        f = self.code.files[rel]
        before = f.masked[:brace].rstrip()
        if nav.initial or not before.endswith("("):
            return
        call = len(before) - 1
        head = _INITIAL.search(f.text, call, close_of(f.masked, call, "(", ")"))
        nav.initial = (self.value(head) or "") if head else ""

    def _add(self, nav: Navigator, name: str, rel: str, at: int, where: tuple[int, int]) -> None:
        keys = self._components(rel, *where)
        known = self.found.screens.get(name)
        if known is not None:
            if keys and known and set(keys) != set(known):
                self.found.twice.add(name)
            return
        self.found.screens[name] = keys
        self.found.sites[name] = (rel, at)
        if name not in nav.screens:
            nav.screens.append(name)
        if not keys:
            self.found.unread.add(name)

    def _components(self, rel: str, start: int, end: int) -> list[Key]:
        """The app's declarations the expression at `start`..`end` of `rel` names: the
        component that draws a screen (and whatever wraps it)."""
        f = self.code.files[rel]
        keys = [k for _, k in self.code.names_in((rel, start, end))]
        for m in _REQUIRE.finditer(f.text, start, end):
            for target in self.code.module(rel, m.group(2)):
                key = self.code.exported(target, m.group(3) or "default")
                if key is not None:
                    keys.append(key)
        return list(dict.fromkeys(keys))

    # the start screen ----------------------------------------------------------------

    def _start_state(self) -> None:
        """The route the app's state starts on (`DEFAULT_ROUTE = { routeName: 'Home' }`),
        and the screen react-native-navigation's root shows."""
        for f in self.code.files.values():
            for name, span in f.decls.items():
                if _DEFAULT_STATE.search(name):
                    m = _ROUTE_NAME.search(f.text, span.start, span.end)
                    value = self.value(m) if m else None
                    if value:
                        self.found.start_state.append(value)
            for m in _SET_ROOT.finditer(f.masked):
                end = close_of(f.masked, m.end() - 1, "(", ")")
                for hit in _NAME.finditer(f.text, m.end(), end):
                    value = self.value(hit)
                    if value:
                        self.found.root_set.append(value)
                        break

    # calls ---------------------------------------------------------------------------

    def calls(self, rel: str) -> tuple[list[int], list[tuple[int, str | None]]]:
        """Every call in file `rel` that may open a screen, in order, with the route name
        it hands on (None when it is not written out: a name known only at run time)."""
        if rel not in self._calls:
            f = self.code.files[rel]
            found: list[tuple[int, str | None]] = []
            for m in _CALL.finditer(f.text):
                if f.in_string(m.start()):
                    continue
                value = self.value(m)
                if value is not None:
                    found.append((m.start(2), value))
                elif ((m.group(2) in _NAV_CALLS or _NAV_RECEIVER.search(m.group(1) or ""))
                      and not f.text.startswith("{", m.end())
                      and not f.text.startswith(")", m.end())):
                    found.append((m.start(2), None))
            for m in _PARAM.finditer(f.text):
                value = self.value(m)
                if value is not None and not f.in_string(m.start()):
                    found.append((m.start(), value))
            for m in _NAME.finditer(f.text):
                if (not f.in_string(m.start())
                        and _NAME_CONTEXT.search(f.masked, max(0, m.start() - 160), m.start())):
                    value = self.value(m)
                    if value is not None:
                        found.append((m.start(), value))
            found.sort(key=lambda c: c[0])
            self._calls[rel] = ([at for at, _ in found], found)
        return self._calls[rel]

    def opened(self, piece: Piece) -> list[tuple[int, str | None]]:
        """The calls in `piece` that may open a screen (see `calls`)."""
        rel, start, end = piece
        where, found = self.calls(rel)
        return found[bisect.bisect_left(where, start):bisect.bisect_right(where, end)]


def navigator(found: Found, rel: str, at: int, tabs: bool) -> Navigator:
    for nav in found.navigators:
        if nav.rel == rel and nav.at == at:
            return nav
    nav = Navigator(rel, at, tabs)
    found.navigators.append(nav)
    return nav


def _tag_end(masked: str, start: int) -> int:
    """Where the JSX tag whose attributes start at `start` ends (its `>`)."""
    depth = 0
    for i in range(start, len(masked)):
        ch = masked[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == ">" and depth == 0 and masked[i - 1] != "=":
            return i
    return len(masked)


def _enclosing(masked: str, at: int) -> int:
    """The `{` of the object literal that holds position `at`."""
    depth = 0
    for i in range(at - 1, -1, -1):
        ch = masked[i]
        if ch in ")]}":
            depth += 1
        elif ch in "([{":
            if depth == 0:
                return i if ch == "{" else -1
            depth -= 1
    return -1


def _value_end(masked: str, start: int) -> int:
    """Where an object's value starting at `start` ends: the `,` or the closing bracket."""
    depth = 0
    for i in range(start, len(masked)):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                return i
            depth -= 1
        elif ch == "," and depth == 0:
            return i
    return len(masked)


_KEY = re.compile(rf"\s*(['\"]?)({js.NAME})\1\s*:\s*")


def _entries(text: str, masked: str, brace: int) -> list[tuple[str, int, int]]:
    """The `key: value` entries of the object literal opening at `brace`: (key, where its
    value starts, where it ends)."""
    out = []
    end = close_of(masked, brace, "{", "}")
    at = brace + 1
    while at < end:
        m = _KEY.match(text, at)
        stop = _value_end(masked, m.end() if m else at)
        if m and stop > m.end():
            out.append((m.group(2), m.end(), stop))
        at = stop + 1
    return out


def _constants(code: Code) -> dict[tuple[str, str], set[str]]:
    """Strings the app names: `const HOME = 'Home'` as ("", "HOME"), and a member of an
    object or enum (`Routes = { Home: 'Home' }`, `enum Routes { Home = 'Home' }`) as
    ("Routes", "Home")."""
    found: dict[tuple[str, str], set[str]] = {}
    for f in code.files.values():
        for name, span in f.decls.items():
            value = f.text[span.start:span.end].strip().removesuffix("as const").strip()
            direct = _DIRECT.fullmatch(value)
            if direct:
                found.setdefault(("", name), set()).add(direct.group(2))
            elif value.startswith("{") or f.text[span.at:span.start].lstrip().startswith(
                    ("enum", "export enum", "export const enum", "const enum")):
                for m in re.finditer(rf"({js.NAME})\s*[:=]\s*(['\"])([^'\"\n]+)\2",
                                     f.text[span.start:span.end]):
                    found.setdefault((name, m.group(1)), set()).add(m.group(3))
    return found
