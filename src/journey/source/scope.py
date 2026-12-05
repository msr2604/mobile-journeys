"""Which screens and paths count. journey never signs in, so anything that needs an account
is out of scope, and so is anything a user cannot get to at all, or can get to only by
taking a step the guard never takes (paying, donating, publishing).

Four rules, applied in this order. Each one writes down *why*, so a person can check it.

1. Names. A screen whose class name says sign-in or account (LoginActivity, SignUp...) is
   sign-in; one that says developer or debug is internal; one that says paying or donating
   (GooglePayActivity, CheckoutView, DonateDialog), or that is the page shown after a
   transaction went through (EditSuccessActivity, ReceiptViewController), is behind a
   safety limit. Names are read word by word, so "Display" is not "pay", "DialogInfo" is
   not "login" and "AppLogo" is not "app log".
2. Signed-in checks in the code. A path whose call site sits under a "signed in?" condition
   (`if (isLoggedIn) { ... }`, or the `else` of a "not signed in" check) is a sign-in path.
   Where the code does not say it plainly (both branches on one line, a check mixed with
   other conditions, a word that is only an argument), the path is not a sign-in path.
   A screen whose every way in is a sign-in path is a sign-in screen; one whose every way in
   is out of scope, some of it behind a safety limit, is behind a safety limit. The app's
   start screen is the exception: launching the app gets there.
3. Links. A screen with no in-scope way in from the app's start is unlinked ("when in
   doubt, leave it out"). A way in is a path, or a chain through helper classes that are
   not screens (adapters, routers). Skipped, and said so, when the code graph is too thin
   to judge single screens.
4. What the referee can see. Android says which activity and which fragments are showing,
   not which Compose destination or Flutter route. Such a screen is told apart by the
   words only it draws (journey.source.words); one that draws none is "unseen": it is
   counted, and left out of coverage, because reaching it cannot be seen.

The rules are generic words and patterns any app uses; nothing is tuned to one app.
"""

import re
from collections.abc import Sequence
from pathlib import Path

from journey.source.code import strip_comments
from journey.source.model import Scope, SourceMap, SourcePath, SourceScreen

# All three are matched against a name split into words (`name_words`:
# "GooglePayActivity" -> "google pay activity"), whole words only.
SIGN_IN_WORDS = re.compile(
    r"\b(?:login|log ?in|sign ?in|sign ?up|create account|account creation|reset password|"
    r"forgot password|change password|two factor|captcha|account menu|account preferences|"
    r"account settings|edit profile|app passwords|authenticat\w*)\b")
INTERNAL_WORDS = re.compile(
    r"\b(?:developer|debug\w*|tester|http log|log viewer|app log|play ?ground)\b|^log$")
# a screen for paying or donating, which only opens by pressing a button the guard refuses,
# and the page an app shows once a payment, an order or a published change went through
SAFETY_WORDS = re.compile(
    r"\b(?:pay|payment|payments|purchase|checkout|billing|donate|"
    r"success|receipt|thank ?you|thanks|order confirmation)\b")
# a "signed in?" test, and its opposite. "authorized" is not here: it is what a permission
# (camera, location) says too.
SIGNED_IN = re.compile(
    r"(?i)\b(?:is|was|has)?_?(?:logged_?in|signed_?in|authenticated)\b|"
    r"\bisLoggedIn\b|\bcurrentUser\s*(?:!=|!==)\s*n(?:ull|il)\b|\bhasAccount\b")
SIGNED_OUT = re.compile(
    r"(?i)\b(?:is)?_?(?:logged_?out|signed_?out|anonymous|temporary_?account|guest)\b|"
    r"\bcurrentUser\s*(?:==|===)\s*n(?:ull|il)\b")
_NEGATED = r"(?:!\s*[\w.]*|\bnot\s+[\w.]*)$"
_NEGATED_AFTER = re.compile(r"\s*(?:\(\s*\))?\s*(?:==\s*false\b|!=\s*true\b|\.not\(\))")
# where a signed-in word is a check: after `if`, `guard` or `while`, or as the condition of
# a branch (`isLoggedIn -> ...`, `isLoggedIn && ...`)
_CONDITION = re.compile(r"\b(?:if|guard|while)\b")
_BRANCH = re.compile(r"\s*(?:\(\s*\))?\s*(?:->|&&)")
_BOTH_BRANCHES = re.compile(r"\belse\b|\s\?\s")    # `if (a) x else y`, `a ? x : y`
_ELSE_START = re.compile(r"\s*\}\s*else\b(\s+if\b)?")
_ELSE_END = re.compile(r"\belse\s*\{\s*$")
_STRING = re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'")
BACK_LINES = 80              # how far up the enclosing conditions are looked for
MIN_LINKED_SHARE = 0.3       # the link rule needs the graph to reach this share of screens


def classify(source: SourceMap, root: Path,
             helper_links: frozenset[tuple[str, str]] = frozenset(),
             app_rules: Sequence[tuple[str, str, str]] = (),
             unnamed: frozenset[str] = frozenset()) -> SourceMap:
    """Set scope and reason on every screen and path of `source` (in place) and return it.
    `helper_links`: extra "A reaches B through a helper class" pairs for the link rule.
    `app_rules`: the app's reviewed (pattern, scope, why) rules from the catalog.
    `unnamed`: the kinds of screen the phone does not name, seen by their words only."""
    screens = {s.name: s for s in source.screens}
    for s in source.screens:
        words = name_words(s.name)
        if SIGN_IN_WORDS.search(words):
            _out(s, Scope.SIGN_IN, "its name says sign-in or account")
        elif INTERNAL_WORDS.search(words):
            _out(s, Scope.INTERNAL, "its name says developer or debug")
        elif SAFETY_WORDS.search(words):
            _out(s, Scope.SAFETY, "its name says paying, donating or a finished transaction, "
                                  "which only opens past a safety limit")
        else:
            for pattern, scope, why in app_rules:
                if re.search(pattern, s.name):
                    _out(s, Scope(scope), f"app rule: {why}")
                    break
    files: dict[str, list[str]] = {}
    for p in source.paths:
        gates = [g for g in (sign_in_gate(root, site, files) for site in p.sites) if g]
        if gates and len(gates) == len(p.sites):
            _out(p, Scope.SIGN_IN, f"every call site is under a signed-in check: {gates[0]}")
    _spread(source, screens)
    _unlinked(source, screens, helper_links)
    _unseen(source, screens, unnamed)
    return source


def name_words(name: str) -> str:
    """A class name as lower-case words: "DescriptionEditSuccessActivity" ->
    "description edit success activity", "URLPayView" -> "url pay view"."""
    spaced = re.sub(r"([a-z0-9])([A-Z])|([A-Z])([A-Z][a-z])", r"\1\3 \2\4", name)
    return re.sub(r"[_\W]+", " ", spaced).strip().lower()


def sign_in_gate(root: Path, site: str, cache: dict[str, list[str]] | None = None) -> str:
    """The condition line that puts `site` ("file:line") behind sign-in, or "". The file is
    read as code: a word in a comment or inside quotes is not a check."""
    rel, _, number = site.rpartition(":")
    cache = cache if cache is not None else {}
    if rel not in cache:
        try:
            code = strip_comments((root / rel).read_text(encoding="utf-8", errors="ignore"))
            cache[rel] = [_STRING.sub('""', line) for line in code.splitlines()]
        except OSError:
            cache[rel] = []
    lines = cache[rel]
    index = int(number) - 1 if number.isdigit() else -1
    if not 0 <= index < len(lines):
        return ""
    for line, in_else in _enclosing(lines, index):
        asked = _asks(line)
        # a signed-in check and we are in its body, or a signed-out check and we are in
        # its else branch. With other conditions next to it (`||`, `&&`) only the body of
        # "this and signed in" is sure; the rest is not decided.
        if ((asked == "in" and not in_else and "||" not in line)
                or (asked == "out" and in_else and "||" not in line and "&&" not in line)):
            return line.strip()[:140]
    return ""


def _asks(line: str) -> str:
    """What a line of code checks: "in" (signed in?), "out" (signed out?), or "" when it
    is no check or it cannot be told. A line with both a signed-in and a signed-out word
    is not decided; neither is a word that is not in a condition (an argument, a name)."""
    signed_in, signed_out = SIGNED_IN.search(line), SIGNED_OUT.search(line)
    found = signed_in or signed_out
    if found is None or (signed_in and signed_out):
        return ""
    before, after = line[:found.start()], line[found.end():]
    if not (_CONDITION.search(before) or _BRANCH.match(after)):
        return ""
    negated = re.search(_NEGATED, before) or _NEGATED_AFTER.match(after)
    if signed_in:
        return "out" if negated else "in"
    return "" if negated else "out"         # "not a guest" is not surely "signed in"


def _enclosing(lines: list[str], index: int) -> list[tuple[str, bool]]:
    """The condition lines around `index`, each with "we are in its else": the line itself
    when it holds one branch only, then the lines that open the blocks around it. An
    `else if` is in the else of every `if` above it in its chain; the block of a line
    that ends `else {` (Swift's `guard ... else {`) is that line's else."""
    own = lines[index]
    found = [] if _BOTH_BRANCHES.search(own) else [(own, False)]
    depth, in_else = 0, _ELSE_START.match(own) is not None
    for j in range(index - 1, max(-1, index - BACK_LINES), -1):
        line = lines[j]
        chain = _ELSE_START.match(line) if depth == 0 else None
        if chain and line.rstrip().endswith("{"):
            if chain.group(1):                  # `} else if (...) {`: a check of its own
                found.append((line, in_else))
            in_else = True                      # the `if`s above decide the opposite for us
            continue
        depth += line.count("}") - line.count("{")
        if depth < 0:
            depth = 0
            found.append((line, in_else or _ELSE_END.search(line) is not None))
            in_else = False
            if re.search(r"\b(fun|func|class|object)\b", line):
                break                           # the function's own line ends the walk
    return found


def _spread(source: SourceMap, screens: dict[str, SourceScreen]) -> None:
    """Out-of-scope spreads: paths from or to an out-of-scope screen are out, and a screen
    whose every way in is out of scope is out too. Repeated until nothing changes.

    The app's start screen is never ruled out this way: launching the app is a way in that
    no path stands for, so "every way in is out of scope" is never true of it."""
    starts = set(source.start.split(",")) - {""}
    for _ in range(len(source.screens) + 1):
        changed = False
        for p in source.paths:
            if p.scope is not Scope.IN:
                continue
            for end in (p.src, p.dst):
                s = screens.get(end)
                if s is not None and s.scope in (Scope.SIGN_IN, Scope.INTERNAL, Scope.SAFETY):
                    _out(p, s.scope, f"{end} is out of scope")
                    changed = True
                    break
        ways_in: dict[str, list[SourcePath]] = {}
        for p in source.paths:
            ways_in.setdefault(p.dst, []).append(p)
        for s in source.screens:
            ways = ways_in.get(s.name, [])
            if s.scope is not Scope.IN or not ways or s.name in starts:
                continue
            if all(w.scope is Scope.SIGN_IN for w in ways):
                _out(s, Scope.SIGN_IN, "every way in needs a signed-in account")
                changed = True
            elif all(w.scope in (Scope.SIGN_IN, Scope.SAFETY) for w in ways):
                _out(s, Scope.SAFETY, "every way in is past a safety limit or needs sign-in")
                changed = True
        if not changed:
            return


def _unlinked(source: SourceMap, screens: dict[str, SourceScreen],
              helper_links: frozenset[tuple[str, str]]) -> None:
    starts = [n for n in source.start.split(",") if n in screens]
    in_scope = [s for s in source.screens if s.scope is Scope.IN]
    if not starts or not in_scope:
        source.notes.append("link rule not applied: the app's start screen is not known")
        return
    out: dict[str, set[str]] = {}
    for p in source.paths:
        if p.scope is Scope.IN:
            out.setdefault(p.src, set()).add(p.dst)
    for src, dst in helper_links:
        if screens[src].scope is Scope.IN and screens[dst].scope is Scope.IN:
            out.setdefault(src, set()).add(dst)
    reached, todo = set(starts), list(starts)
    while todo:
        for nxt in out.get(todo.pop(), ()):
            if nxt not in reached:
                reached.add(nxt)
                todo.append(nxt)
    linked = [s for s in in_scope if s.name in reached]
    if len(linked) < MIN_LINKED_SHARE * len(in_scope):
        source.notes.append(
            f"link rule not applied: the code graph reaches only {len(linked)} of "
            f"{len(in_scope)} in-scope screens from {source.start}, too thin to judge")
        return
    for s in in_scope:
        if s.name not in reached:
            _out(s, Scope.UNLINKED, f"the code shows no in-scope way in from {source.start}")
    for p in source.paths:
        if p.scope is Scope.IN and (screens[p.src].scope is not Scope.IN
                                    or screens[p.dst].scope is not Scope.IN):
            _out(p, Scope.UNLINKED, "one end is unlinked")


def _unseen(source: SourceMap, screens: dict[str, SourceScreen],
            unnamed: frozenset[str]) -> None:
    """Screens the phone does not name (of a kind in `unnamed`) that are otherwise in scope
    and draw no words of their own, and the paths that touch them."""
    hidden = [s for s in source.screens
              if s.kind in unnamed and s.scope is Scope.IN and not s.texts]
    if not hidden:
        return
    for s in hidden:
        _out(s, Scope.UNSEEN, f"a {s.kind} screen that draws no words of its own: the phone "
                              "does not say which one is showing, so reaching it cannot be "
                              "counted")
    for p in source.paths:
        if p.scope is Scope.IN and any(
                end in screens and screens[end].scope is Scope.UNSEEN
                for end in (p.src, p.dst)):
            _out(p, Scope.UNSEEN, "one end is a screen the phone cannot tell apart")
    kinds = ", ".join(sorted({s.kind for s in hidden}))
    source.notes.append(
        f"{len(hidden)} screens the phone does not name ({kinds}) are counted but left out "
        "of coverage: they draw no words of their own, so the referee cannot see which one "
        "is showing")


def _out(item: SourceScreen | SourcePath, scope: Scope, why: str) -> None:
    item.scope, item.why = scope, why
