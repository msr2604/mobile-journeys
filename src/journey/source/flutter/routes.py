"""Flutter routes: which widgets are screens, where the app's code navigates, and where the
app opens.

A widget is a screen when it is shown as a route:
- a GoRouter route, `GoRoute(path: ..., builder: ...)` (or `pageBuilder:`), nested
  `routes:` included; a GetX `GetPage(name: ..., page: ...)`
- what a page route builds: `MaterialPageRoute(builder: (_) => X())`,
  `CupertinoPageRoute`, `PageRouteBuilder(pageBuilder: ...)`, an app's own route class
- an entry of a named-route table, `routes: {'/x': (context) => X()}`, and an app's `home:`
- a widget handed to a navigation wrapper: a widget of the app's whose own page route
  shows one of its parameters (`MaterialPageRoute(builder: (_) => target)` in
  `NavTile({this.target})`). Where the app builds `NavTile(target: AboutPage())`, AboutPage
  is a screen, and the code that builds the tile can open it. A parameter handed a
  variable or anything else that is not a widget written out is counted in the notes.

The widget a builder shows is the first widget of the app's own it builds that is not a
wrapper (a widget handed a `child:`, `body:` or `builder:` is a frame around the screen,
not the screen). A builder that builds no widget itself is followed into the functions it
calls, two calls deep, and each widget they return is a screen.

A navigation call is `Navigator.push(context, MaterialPageRoute(...))` (the route says
where), or a call named `push`, `go`, `pushNamed`, `pushReplacement`, `goNamed`... handed a
route: a path (`'/settings'`, matched against the route table, `:id` matching anything), a
route name, or a constant or a function that names a route's path constant
(`AppRoutes.SEARCH()` whose body is `'/${_Routes.SEARCH_PAGE}'`). What none of these
resolves is counted in the notes, not guessed.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from journey.source import scan
from journey.source.code import close_of
from journey.source.flutter.widgets import Code, Piece

_GO_ROUTE = re.compile(r"(?<![\w.])(GoRoute|GetPage)\s*\(")
_PAGE_ROUTE = re.compile(r"(?<![\w.])(\w*PageRoute\w*|PageRouteBuilder)\s*(?:<[^<>()]*>)?\s*\(")
_ROUTE_TABLE = re.compile(r"\broutes\s*:\s*(?:<[^<>{}]*>\s*)?\{")
_HOME = re.compile(r"\bhome\s*:")
_GO_ROUTER = re.compile(r"(?<![\w.])GoRouter\s*\(")
_NAVIGATES = re.compile(r"(?:\bGet\s*\.\s*(to|toNamed|off|offNamed|offAll|offAllNamed)|"
                        r"\.\s*(push|pushReplacement|replace|go|goNamed|pushNamed|"
                        r"pushReplacementNamed|popAndPushNamed|pushNamedAndRemoveUntil|"
                        r"pushAndRemoveUntil|restorablePushNamed))\s*(?:<[^<>()]*>)?\s*\(")
_WRAPPER_ARGS = re.compile(r"^\s*(child|body|builder|home)\s*:")
_DOTTED = re.compile(r"[A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)*")
_CONST = re.compile(r"\bconst\s+(?:String\s+)?(\w+)\s*=\s*(['\"])([^'\"$\\\n]*)\2\s*;")
_RETURN = re.compile(r"\breturn\b|=>")
_LITERAL = re.compile(r"(['\"])((?:[^'\"\\\n]|\\.)*)\1")
_DIALOGS = re.compile(r"\b(showDialog|showModalBottomSheet|showCupertinoModalPopup|"
                      r"showGeneralDialog|showCupertinoDialog)\s*(?:<[^<>()]*>)?\s*\(")
_UNREAD_ROUTERS = re.compile(r"\b(onGenerateRoute|@RoutePage|AutoRoute\s*\(|BeamLocation)\b")
FOLLOW = 2                     # how many calls deep a builder is followed


@dataclass(slots=True)
class Route:
    """A route of the app's route table: how it is named, and what it shows."""

    screens: list[str]
    path: str | None = None        # the whole path, when it can be read ("/guides/nova")
    name: str = ""                 # GoRoute(name: ...)
    idents: list[str] = field(default_factory=list)   # constants its path is written with


@dataclass(slots=True)
class Routes:
    """What the reader found: the route table, every screen, and where code navigates."""

    table: list[Route] = field(default_factory=list)
    screens: dict[str, None] = field(default_factory=dict)     # in the order found
    start: list[str] = field(default_factory=list)
    unresolved: int = 0
    unread_builders: int = 0
    consts: dict[str, str] = field(default_factory=dict)
    wrappers: dict[str, tuple[str, ...]] = field(default_factory=dict)   # widget id -> the
    #                                         parameters whose widget its page route shows
    unread_handed: int = 0           # widgets handed to a wrapper that cannot be read


def args(masked: str, open_at: int) -> list[tuple[int, int]]:
    """The top-level arguments of the call whose `(` is at `open_at`, as (start, end)."""
    close = close_of(masked, open_at, "(", ")")
    found, depth, start = [], 0, open_at + 1
    for i in range(open_at + 1, close):
        ch = masked[i]
        if ch in "([{" or (ch == "<" and masked[i + 1:i + 2].isalpha()):
            depth += 1
        elif ch in ")]}" or (ch == ">" and depth and masked[i - 1] not in "=-"):
            depth -= 1
        elif ch == "," and depth == 0:
            found.append((start, i))
            start = i + 1
    if masked[start:close].strip():
        found.append((start, close))
    return found


def named(masked: str, spans: list[tuple[int, int]]) -> dict[str, tuple[int, int]]:
    """Named arguments (`path: ...`) -> where their value is."""
    out = {}
    for start, end in spans:
        m = re.match(r"\s*(\w+)\s*:", masked[start:end])
        if m:
            out[m.group(1)] = (start + m.end(), end)
    return out


def lambda_body(masked: str, start: int, end: int) -> tuple[int, int]:
    """The body of a closure written between `start` and `end` (`(ctx) => X()` or
    `(ctx) { ... }`); the whole value when it is not a closure."""
    m = re.match(r"\s*(?:\([^()]*(?:\([^()]*\)[^()]*)*\)\s*)?(?:async\s*)?(=>|\{)",
                 masked[start:end])
    if not m:
        return start, end
    body = start + m.start(1)
    if m.group(1) == "{":
        return body, close_of(masked, body, "{", "}")
    return body + 2, end


class Reader:
    """Reads the routes of one code base (`Code`)."""

    def __init__(self, code: Code) -> None:
        self.code = code
        self.found = Routes(consts=_constants(code))
        self._targets: dict[Piece, list[tuple[int, list[str]]]] = {}
        self.route_classes = scan.descendants(code.classes, {"PageRoute", "MaterialPageRoute",
                                                             "CupertinoPageRoute",
                                                             "PageRouteBuilder"})

    # ---- what a builder shows ----------------------------------------------------------
    def first_widget(self, rel: str, start: int, end: int) -> str:
        """The first widget of the app's own built between `start` and `end` that is not a
        wrapper around another (see the module's docstring)."""
        masked = self.code.files[rel].masked
        for at, name in self.code.built((rel, start, end)):
            paren = masked.find("(", at)
            spans = args(masked, paren)
            if not any(_WRAPPER_ARGS.match(masked[s:e]) for s, e in spans):
                return name
        return ""

    def shown(self, rel: str, start: int, end: int, depth: int = 0) -> list[str]:
        """The screens a builder's body (between `start` and `end`) shows."""
        masked = self.code.files[rel].masked
        found = [w for at in _returns(masked, start, end)
                 if (w := self.first_widget(rel, at, _expression_end(masked, at, end)))]
        if not found and depth == 0:
            found = [w] if (w := self.first_widget(rel, start, end)) else []
        if not found and depth < FOLLOW:
            for piece in self.code.calls((rel, start, end)):
                found += self.shown(*piece, depth=depth + 1)
        return list(dict.fromkeys(found))

    def _builder(self, rel: str, value: tuple[int, int]) -> list[str]:
        """The screens a `builder:` value shows: a closure, or a function named."""
        masked = self.code.files[rel].masked
        start, end = lambda_body(masked, *value)
        if (start, end) == value and re.fullmatch(r"\s*\w+\s*", masked[start:end]):
            # a builder handed by name (a tear-off): the function's body
            pieces = self.code.function(rel, masked[start:end].strip())
            return [s for p in pieces for s in self.shown(*p, depth=1)]
        return self.shown(rel, start, end)

    def _add(self, screens: list[str]) -> list[str]:
        """Note `screens` as screens of the app, and hand them back."""
        for s in screens:
            self.found.screens.setdefault(s, None)
        return screens

    # ---- the route table -----------------------------------------------------------
    def read_table(self) -> None:
        """Every GoRoute / GetPage, named-route table entry and `home:` of the app."""
        for rel, f in self.code.files.items():
            nest: list[tuple[int, str | None]] = []           # enclosing routes' ends, paths
            for m in _GO_ROUTE.finditer(f.masked):
                open_at = m.end() - 1
                while nest and nest[-1][0] < open_at:
                    nest.pop()
                route = self._go_route(rel, m.group(1), open_at, nest[-1][1] if nest else "")
                nest.append((close_of(f.masked, open_at, "(", ")"), route.path))
            for m in _ROUTE_TABLE.finditer(f.masked):
                self._route_table(rel, m.end() - 1)
            for m in _HOME.finditer(f.masked):
                end = _value_end(f.masked, m.end())
                self.found.start += self._add(self._builder(rel, (m.end(), end)))

    def _go_route(self, rel: str, kind: str, open_at: int, parent: str | None) -> Route:
        """One GoRoute or GetPage, inside the route whose path is `parent` ("" at the top,
        None when that path cannot be read)."""
        f = self.code.files[rel]
        values = named(f.masked, args(f.masked, open_at))
        path_key = "path" if kind == "GoRoute" else "name"
        path_at = values.get(path_key)
        written = f.text[path_at[0]:path_at[1]] if path_at else ""
        build = values.get("builder") or values.get("pageBuilder") or values.get("page")
        screens = self._add(self._builder(rel, build)) if build else []
        if build and not screens:
            self.found.unread_builders += 1
        name_at = values.get("name") if kind == "GoRoute" else None
        route = Route(screens, _join(parent, self._literal(written)),
                      _unquote(f.text[name_at[0]:name_at[1]]) if name_at else "",
                      [_last(d) for d in _DOTTED.findall(_code_of(written))])
        self.found.table.append(route)
        return route

    def _route_table(self, rel: str, brace: int) -> None:
        """A named-route table `{'/x': (context) => X(), ...}` whose `{` is at `brace`."""
        f = self.code.files[rel]
        close = close_of(f.masked, brace, "{", "}")
        for start, end in _entries(f.masked, brace, close):
            key, _, _ = f.masked[start:end].partition(":")
            colon = start + len(key) + 1
            written = f.text[start:start + len(key)]
            screens = self._add(self._builder(rel, (colon, end)))
            self.found.table.append(Route(screens, self._literal(written), "",
                                          [_last(d) for d in _DOTTED.findall(_code_of(written))]))

    def read_wrappers(self) -> None:
        """Every navigation wrapper of the app (the module's docstring): widget id -> the
        parameters its page route shows."""
        for widget in sorted(self.code.widgets):
            params = self._parameters(widget)
            if not params[0] and not params[1]:
                continue
            handed: set[str] = set()
            for rel, start, end in self.code.class_code(widget):
                masked = self.code.files[rel].masked
                for m in _PAGE_ROUTE.finditer(masked, start, end):
                    build = named(masked, args(masked, m.end() - 1))
                    value = build.get("builder") or build.get("pageBuilder")
                    if value and not self._builder(rel, value):
                        shown = set(re.findall(r"(?<![\w$])(?:widget\s*\.\s*)?([a-z_]\w*)",
                                               masked[value[0]:value[1]]))
                        handed |= shown & ({p for p in params[0] if p} | params[1])
            if handed:
                self.found.wrappers[widget] = tuple(sorted(handed))

    def _parameters(self, widget: str) -> tuple[list[str | None], set[str]]:
        """A widget's constructor parameters that set a field (`this.x`): the positional
        ones in order (None for one that sets no field), and the named ones."""
        cls = self.code.classes[widget]
        for rel, start, end in self.code.bodies.get(widget, ())[:1]:
            masked = self.code.files[rel].masked
            m = re.compile(rf"(?<![\w.$]){re.escape(cls.name)}\s*\(").search(masked, start, end)
            if not m:
                break
            positional: list[str | None] = []
            by_name: set[str] = set()
            for s, e in args(masked, m.end() - 1):
                value = masked[s:e].strip()
                inner = re.findall(r"\bthis\s*\.\s*(\w+)", value)
                if value[:1] == "{":                    # the named ones
                    by_name.update(inner)
                elif value[:1] == "[":                  # optional positional ones
                    positional.extend(inner)
                else:
                    field_ = re.search(r"\bthis\s*\.\s*(\w+)", value)
                    positional.append(field_.group(1) if field_ else None)
            return positional, by_name
        return [], set()

    def handed(self, piece: Piece) -> Iterator[tuple[int, list[str]]]:
        """The widgets `piece` hands to a navigation wrapper, with where: each is a screen
        the wrapper can open."""
        rel = piece[0]
        masked = self.code.files[rel].masked
        for at, widget in self.code.built(piece):
            params = self.found.wrappers.get(widget)
            if not params:
                continue
            spans = args(masked, masked.find("(", at))
            values = named(masked, spans)
            positional = [s for s in spans if not re.match(r"\s*\w+\s*:", masked[s[0]:s[1]])]
            fields, _ = self._parameters(widget)
            for p in params:
                value = values.get(p)
                if value is None and p in fields and fields.index(p) < len(positional):
                    value = positional[fields.index(p)]
                if value is None:
                    continue
                shown = self.first_widget(rel, *value)
                if shown:
                    yield at, [shown]
                elif masked[value[0]:value[1]].strip() not in ("null", ""):
                    self.found.unread_handed += 1

    def read_page_routes(self) -> None:
        """What every page route in the code builds is a screen, and so is what a
        navigation call's builder builds (`Get.to(() => X())`, `push(myRoute((_) => X()))`)
        and a widget handed to a navigation wrapper."""
        self.read_wrappers()
        for rel, f in self.code.files.items():
            for _, screens in self.handed((rel, 0, len(f.masked))):
                self._add(screens)
        self.found.unread_handed = 0          # counted again where a screen's code hands it
        for rel, f in self.code.files.items():
            for _, screens in self.page_routes((rel, 0, len(f.masked))):
                self._add(screens)
            for m in _NAVIGATES.finditer(f.masked):
                route = _route_argument(f.masked, args(f.masked, m.end() - 1))
                if route and "=>" in f.masked[route[0]:route[1]] \
                        and not _PAGE_ROUTE.search(f.masked, *route):
                    self._add(self._closure_route(rel, route))

    def _closure_route(self, rel: str, route: tuple[int, int]) -> list[str]:
        """The screen a route argument built from a closure shows: the first widget the
        closure builds."""
        return [w] if (w := self.first_widget(rel, *route)) else []

    def page_routes(self, piece: Piece) -> Iterator[tuple[int, list[str]]]:
        """The page routes made in `piece`, with where and what each shows."""
        rel, start, end = piece
        masked = self.code.files[rel].masked
        for m in _PAGE_ROUTE.finditer(masked, start, end):
            values = named(masked, args(masked, m.end() - 1))
            build = values.get("builder") or values.get("pageBuilder")
            if build:
                yield m.start(), self._builder(rel, build)
        for at, name in self.code.built(piece):
            if name in self.route_classes:              # the app's own route class
                close = close_of(masked, masked.find("(", at), "(", ")")
                yield at, [w] if (w := self.first_widget(rel, at + len(name), close)) else []

    # ---- where code navigates ------------------------------------------------------
    def targets(self, piece: Piece) -> list[tuple[int, list[str]]]:
        """The navigation in `piece`: where each call is and the screens it opens (worked
        out once a piece)."""
        if piece not in self._targets:
            self._targets[piece] = [*self.page_routes(piece), *self._navigation(piece),
                                    *self.handed(piece)]
        return self._targets[piece]

    def _navigation(self, piece: Piece) -> Iterator[tuple[int, list[str]]]:
        rel, start, end = piece
        f = self.code.files[rel]
        for m in _NAVIGATES.finditer(f.masked, start, end):
            spans = args(f.masked, m.end() - 1)
            route = _route_argument(f.masked, spans)
            if route is None:
                continue
            value, call = f.text[route[0]:route[1]], m.group(1) or m.group(2)
            if _PAGE_ROUTE.search(f.masked, *route):
                continue                                   # the page route says where
            if "=>" in value:          # Get.to(() => X()), or a route made by the app's own
                found = self._closure_route(rel, route)         # function from a builder
            else:
                found = self.resolve(rel, value, by_name=call.endswith("Named"))
            if found:
                yield m.start(), found
            else:
                self.found.unresolved += 1

    def resolve(self, rel: str, value: str, by_name: bool = False) -> list[str]:
        """The screens a route argument (a path, a name, a constant, a call) opens."""
        value = value.strip()
        if value[:1] in "'\"":
            return self._by_literal(self._literal(value), _unquote(value), by_name)
        head = _DOTTED.match(value)
        if not head:
            return []
        last = _last(head.group(0))
        receiver = head.group(0).replace(" ", "").split(".")[-2] if "." in head.group(0) else ""
        found = self._by_ident([last])
        if not found and last in self.found.consts:
            found = self._by_literal(self.found.consts[last], self.found.consts[last], by_name)
        if not found:
            for piece in self.code.function(rel, last, receiver):
                found += self._by_body(piece)
        return list(dict.fromkeys(found))

    def _by_body(self, piece: Piece) -> list[str]:
        """A function or getter that makes a route: the last route constant it names, or
        the path it writes."""
        rel, start, end = piece
        text = self.code.files[rel].text[start:end]
        found = self._by_ident([_last(d) for d in _DOTTED.findall(_code_of(text))])
        if not found:
            literal = _LITERAL.search(text)
            found = self._by_literal(self._literal(literal.group(0)), "", False) if literal else []
        return found

    def _by_ident(self, idents: list[str]) -> list[str]:
        for ident in reversed(idents):
            routes = [r for r in self.found.table if ident in r.idents and r.screens]
            if routes:
                return [s for r in routes for s in r.screens]
        return []

    def _by_literal(self, path: str | None, name: str, by_name: bool) -> list[str]:
        if by_name or path is None:
            hits = [r for r in self.found.table if name and r.name == name]
            if hits or path is None:
                return [s for r in hits for s in r.screens]
        return [s for r in self.found.table if r.path is not None and _same_path(r.path, path)
                for s in r.screens]

    def _literal(self, written: str) -> str | None:
        """A path as written (a string, a constant, `'${A.B}/:id'`), read through the app's
        constants; None when part of it cannot be read."""
        written = written.strip()
        if not written:
            return None
        if written[:1] not in "'\"":
            return self.found.consts.get(_last(written)) if _DOTTED.fullmatch(written) else None
        out = ""
        for piece in re.split(r"(\$\{[^}]*\}|\$\w+)", _unquote(written)):
            if piece.startswith("$"):
                value = self.found.consts.get(_last(piece.strip("${}")))
                if value is None:
                    return None
                out += value
            else:
                out += piece
        return out

    # ---- where the app opens -------------------------------------------------------
    def read_start(self) -> None:
        """GoRouter's `initialLocation`, else its `/` route; and any `home:` (read with the
        table)."""
        for rel, f in self.code.files.items():
            for m in _GO_ROUTER.finditer(f.masked):
                values = named(f.masked, args(f.masked, m.end() - 1))
                if "initialLocation" in values:
                    s, e = values["initialLocation"]
                    self.found.start += self.resolve(rel, f.text[s:e])
        if not self.found.start:
            self.found.start += [s for r in self.found.table if r.path == "/" for s in r.screens]

    def notes(self) -> list[str]:
        """What a person should know about what was not read."""
        out = []
        if self.found.unread_builders:
            out.append(f"{self.found.unread_builders} flutter routes build their screen in a "
                       "way this reader cannot follow; they are not counted")
        if self.found.unresolved:
            out.append(f"{self.found.unresolved} calls in flutter screens' code that may "
                       "navigate (push, go...) name a route this reader cannot resolve (built "
                       "at run time, handed in, or not a route at all); they are not counted "
                       "as paths")
        if self.found.wrappers:
            out.append(f"{len(self.found.wrappers)} flutter widgets open the page they are "
                       "handed (" + ", ".join(sorted(self.found.wrappers)) + "); each page "
                       "handed to one is read as a screen")
        if self.found.unread_handed:
            out.append(f"{self.found.unread_handed} pages handed to such a widget in "
                       "flutter screens' code are a variable or built at run time; they are "
                       "not counted")
        if self.code.unsettled:
            out.append("flutter classes declared in more than one file are used where this "
                       "reader cannot tell which one is meant (" +
                       ", ".join(sorted(self.code.unsettled)) + "); those uses are not "
                       "followed")
        dialogs = sum(len(_DIALOGS.findall(f.masked)) for f in self.code.files.values())
        if dialogs:
            out.append(f"{dialogs} flutter dialogs and bottom sheets are shown over a screen; "
                       "they are not counted as screens of their own")
        unread = {m.group(1) for f in self.code.files.values()
                  for m in _UNREAD_ROUTERS.finditer(f.text)}
        if unread:
            out.append("routes made by " + ", ".join(sorted(unread)) + " are not read")
        return out


def _constants(code: Code) -> dict[str, str]:
    """`const NAME = 'value'` across the app, for names declared once."""
    seen: dict[str, set[str]] = {}
    for f in code.files.values():
        for m in _CONST.finditer(f.text):
            seen.setdefault(m.group(1), set()).add(m.group(3))
    return {name: next(iter(values)) for name, values in seen.items() if len(values) == 1}


def _returns(masked: str, start: int, end: int) -> list[int]:
    """Where each `return` / `=>` expression between `start` and `end` begins, of the code
    itself: one inside a call's brackets belongs to a closure handed to that call."""
    found = []
    for m in _RETURN.finditer(masked, start, end):
        inside = masked[start:m.start()]
        if inside.count("(") + inside.count("[") == inside.count(")") + inside.count("]"):
            found.append(m.end())
    return found


def _expression_end(masked: str, at: int, limit: int) -> int:
    depth = 0
    for i in range(at, limit):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return i
        elif ch in ";," and depth == 0:
            return i
    return limit


def _value_end(masked: str, at: int) -> int:
    """Where a named argument's value that starts at `at` ends."""
    return _expression_end(masked, at, len(masked))


def _entries(masked: str, brace: int, close: int) -> list[tuple[int, int]]:
    """The top-level `key: value` entries of a map literal from `{` to `}`."""
    found, depth, start = [], 0, brace + 1
    for i in range(brace + 1, close):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            found.append((start, i))
            start = i + 1
    if masked[start:close].strip():
        found.append((start, close))
    return [(s, e) for s, e in found if ":" in masked[s:e]]


def _route_argument(masked: str, spans: list[tuple[int, int]]) -> tuple[int, int] | None:
    """The argument of a navigation call that is the route: the first that is not the
    `context` or a named argument (`extra:`)."""
    for start, end in spans:
        value = masked[start:end].strip()
        if value in ("context", "ctx", "_") or re.match(r"\w+\s*:", value):
            continue
        return start, end
    return None


def _code_of(written: str) -> str:
    """The code in a value, in order: what is outside strings and what is inside a
    `${...}` written in one. The words of the strings are blanked."""
    out, quote, depth = [], "", 0
    for i, ch in enumerate(written):
        if depth:                                  # inside `${...}`: code
            depth += {"{": 1, "}": -1}.get(ch, 0)
            out.append(" " if depth == 0 or ch in "'\"" else ch)
        elif quote:
            if ch == quote:
                quote = ""
            elif ch == "{" and written[i - 1] == "$":
                depth = 1
            out.append(" ")
        else:
            quote = ch if ch in "'\"" else ""
            out.append(" " if quote else ch)
    return "".join(out)


def _last(dotted: str) -> str:
    return dotted.replace(" ", "").split(".")[-1]


def _unquote(written: str) -> str:
    m = _LITERAL.search(written)
    return m.group(2) if m else written.strip()


def _join(parent: str | None, child: str | None) -> str | None:
    if child is None or parent is None:
        return None
    if child.startswith("/") or not parent:
        return child
    return parent.rstrip("/") + "/" + child


def _same_path(route: str, path: str) -> bool:
    """Is `path` (from a navigation call) the route's path? `:id` in the route matches
    anything; the query and a trailing slash do not count."""
    def parts(p: str) -> list[str]:
        return [x for x in p.split("?", maxsplit=1)[0].split("/") if x]
    a, b = parts(route), parts(path)
    return len(a) == len(b) and all(x.startswith(":") or x == y for x, y in zip(a, b, strict=True))
