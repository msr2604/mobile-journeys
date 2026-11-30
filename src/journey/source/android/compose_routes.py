"""An app's own route types in Kotlin: which types name screens, the `when` that maps a
route to the composable it draws, and the places code hands a route on.

Many Compose apps keep their screens in a type of their own: a sealed class or interface,
or an enum (`sealed class Route { data object Home : Route() }`), often in shared
Kotlin Multiplatform code. A route is drawn by a typed destination (`composable<Route.Home>`)
or by a `when` over the current route (`when (route) { is Route.Home -> HomeScreen() }`),
and opened by handing a route value on: `navController.navigate(Route.Home)`, a back stack
(`backStack.add(Route.Detail(id))`), a sheet's route state (`sheetRoute = Route.Detail`),
or a callback (`openRoute(Route.Detail(id))`).

A type is a route type when a typed destination names one of its members (or a member
extends it), when it is the element type of a back stack the app keeps itself (a list
held in a variable named `...backStack`), or when it extends Navigation 3's `NavKey`. A
type's name says nothing: "Route" is a bus route in a transit app, and an enum of
onboarding pages named `...Screen` is not a set of screens.
"""

import re
from dataclasses import dataclass, field

from journey.source.code import close_of, line_of, split_top, type_name
from journey.source.lang import kotlin

_TYPED = re.compile(r"\b(?:composable|dialog|bottomSheet|entry)\s*<\s*([\w.]+)\s*>")
_STACK = re.compile(r"\b\w*[bB]ackStack\b[^\n=]*?[:=][^\n]*?\b(?:mutableStateListOf|"
                    r"SnapshotStateList|NavBackStack|ArrayDeque|MutableList|mutableListOf|"
                    r"List|Stack)\s*<\s*([\w.]+)\s*>")
_INTERFACE = re.compile(r"\binterface\s+(\w+)\s*(?:<[^>{]*>)?\s*:\s*([^{\n]+)")
_NAV_KEY = "NavKey"                    # Navigation 3: a route is a NavKey
_WHEN = re.compile(r"\bwhen\b\s*(?:\([^{}]*\))?\s*\{")
_ENUM_BODY = re.compile(r"\benum\s+class\s+(\w+)[^{]*\{")
# calls that read or compare routes, not open them
_NOT_OPENING = {"setOf", "listOf", "mapOf", "arrayOf", "hashSetOf", "mutableSetOf",
                "emptyList", "equals", "contains", "typeOf", "toRoute", "hasRoute",
                "currentRouteAs", "currentRouteMatches", "require", "check", "assert",
                "println", "log", "d", "i", "w", "e",
                # where the app starts, not a step: the graph's or the back stack's first route
                "NavHost", "NavDisplay", "rememberNavBackStack", "mutableStateListOf"}
_DRAWS = re.compile(r"\b[A-Z]\w*\s*[({]")


@dataclass(slots=True)
class RouteTypes:
    """The route types of an app and their members (by plain name)."""

    types: set[str] = field(default_factory=set)
    members: set[str] = field(default_factory=set)       # classes and enum entries

    def owns(self, dotted: str) -> bool:
        """Is `Route.Home` (or a plain `Home`) one of the routes?"""
        parts = [p for p in dotted.split(".") if p]
        if len(parts) > 1 and parts[-2] in self.types:
            return True
        return bool(parts) and parts[-1] in self.members


def route_types(texts: dict[str, str]) -> RouteTypes:
    """The route types declared or used across the Kotlin files `texts` (by file)."""
    classes = [c for rel, text in texts.items() for c in kotlin.classes(text, rel)]
    supers = {c.name: set(c.supers) for c in classes}
    for text in texts.values():                # interfaces: `sealed interface Route : NavKey`
        for m in _INTERFACE.finditer(text):
            supers.setdefault(m.group(1), set()).update(
                type_name(x) for x in split_top(m.group(2)) if x.strip())
    found = RouteTypes()
    for text in texts.values():
        for m in _TYPED.finditer(text):
            parts = m.group(1).split(".")
            if len(parts) > 1:
                found.types.add(parts[-2])
            else:                          # `composable<Home>`: Home's own route type
                found.types |= supers.get(parts[-1], set())
        for m in _STACK.finditer(text):
            found.types.add(m.group(1).split(".")[-1])
    found.types |= {name for name, sup in supers.items() if _NAV_KEY in sup}
    found.types -= {"Any", "String", "Int", "Long", "Unit", "NavBackStackEntry", _NAV_KEY}
    found.members = {c.name for c in classes if supers[c.name] & found.types}
    for text in texts.values():
        for m in _ENUM_BODY.finditer(text):
            if m.group(1) in found.types:
                body = text[m.end():close_of(text, m.end() - 1, "{", "}")].split(";")[0]
                found.members |= {e.group(1) for part in split_top(body)
                                  if (e := re.match(r"\s*([A-Za-z_]\w*)", part))}
    return found


def when_destinations(text: str, routes: RouteTypes) -> list[tuple[str, int, int, int]]:
    """Routes a `when` maps to what they draw: (route name, line, body start, body end).
    A `when` counts when at least two of its branches are routes that draw something (call
    a composable, a capitalised function); a branch that only computes a value is not a
    screen."""
    found: list[tuple[str, int, int, int]] = []
    for m in _WHEN.finditer(text):
        opened = m.end() - 1
        branches = _branches(text, opened + 1, close_of(text, opened, "{", "}"))
        mapped = [(name, at, start, end) for conditions, at, start, end in branches
                  for name in conditions
                  if routes.owns(name) and _DRAWS.search(text, start, end)]
        if len({name for name, *_ in mapped}) >= 2:
            found += [(name.split(".")[-1], line_of(text, at), start, end)
                      for name, at, start, end in mapped]
    return found


def _branches(text: str, start: int, end: int) -> list[tuple[list[str], int, int, int]]:
    """A `when` body's branches: (conditions, where they are, body start, body end)."""
    out: list[tuple[list[str], int, int, int]] = []
    i = start
    while i < end:
        arrow = _arrow(text, i, end)
        if arrow < 0:
            break
        condition = text[i:arrow]
        body = arrow + 2
        while body < end and text[body] in " \t":
            body += 1
        if body < end and text[body] == "{":
            body_end = close_of(text, body, "{", "}")
        else:
            body_end = _line_end(text, body, end)
        names = [re.sub(r"^\s*is\s+", "", c).strip() for c in split_top(condition)]
        names = [n for n in names if re.fullmatch(r"[\w.]+", n) and n != "else"]
        out.append((names, i + len(condition) - len(condition.lstrip()), body, body_end))
        i = body_end + 1
    return out


def _arrow(text: str, start: int, end: int) -> int:
    """The next `->` outside brackets, or -1."""
    depth = 0
    for i in range(start, end):
        ch = text[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and text.startswith("->", i):
            return i
    return -1


def _line_end(text: str, start: int, end: int) -> int:
    depth = 0
    for i in range(start, end):
        ch = text[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "\n" and depth <= 0:
            return i
    return end


def route_values(text: str, routes: RouteTypes, skip_calls: set[str],
                 ) -> list[tuple[int, str]]:
    """Where code hands a route on (`openRoute(Route.Detail(id))`, `backStack.add(Home)`,
    `sheetRoute = Route.Detail`, `return Route.Home`): (position, the route as written).
    Reading or comparing a route (`is Route.Home`, `== Route.Home`, `Route.Home::class`,
    `toRoute<Route.Home>()`, a `when` condition) is not opening it, and neither is a route
    handed to one of `skip_calls` (read on its own by the caller)."""
    if not routes.types and not routes.members:
        return []
    names = sorted(routes.types | routes.members, key=len, reverse=True)
    pattern = re.compile(r"\b((?:[\w]+\s*\.\s*)*(?:" + "|".join(map(re.escape, names))
                         + r")(?:\s*\.\s*[A-Za-z_]\w*)?)\b")
    found: list[tuple[int, str]] = []
    for m in pattern.finditer(text):
        dotted = re.sub(r"\s+", "", m.group(1))
        if not routes.owns(dotted) and not routes.owns(dotted.rsplit(".", 1)[0]):
            continue
        if dotted.split(".")[-1] in routes.types:
            continue                       # the type itself, not one route
        before = text[max(0, m.start() - 200):m.start()].rstrip()[-12:]
        after = text[m.end():m.end() + 4].lstrip()
        if (after.startswith(("->", "::", ">", "?>"))
                or re.search(r"(?:\bis|\bas\??|[<!=]=|<|\bfun|\bclass|\bobject|\bimport"
                             r"|\bpackage|\.)$", before)
                or not re.search(r"(?:[(,]|[^=!<>]=|->|\breturn)$", before)):
            continue
        call = _enclosing_call(text, m.start())
        if call in _NOT_OPENING or call in skip_calls:
            continue
        found.append((m.start(), dotted))
    return found


def _enclosing_call(text: str, at: int) -> str:
    """The name of the call whose brackets `at` is in, if it is in one on its line."""
    depth = 0
    for i in range(at - 1, max(-1, at - 400), -1):
        ch = text[i]
        if ch in ")]":
            depth += 1
        elif ch in "([":
            if depth == 0:
                name = re.search(r"(\w+)\s*$", text[max(0, i - 60):i])
                return name.group(1) if ch == "(" and name else ""
            depth -= 1
        elif ch in "{};":
            return ""
    return ""
