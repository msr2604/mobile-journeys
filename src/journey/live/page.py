"""The dashboard page, put together from its parts.

The page is written as separate files (journey/live/web): a skeleton, a stylesheet and
eight small script modules. The modules use `import` and `export`, so the pure ones can be
tested on their own with `node --test`. What a browser gets is one self-contained page: the
same bundle serves the live dashboard and the saved report, which must open from a folder
with no server.

Bundling is deliberately simple, because the modules follow two rules a test enforces:
every `import` is one line, and names are unique across modules. So the bundle is the
modules in dependency order with the `import` lines dropped and the `export` word removed.
"""

import json
import re
from functools import cache
from importlib import resources
from typing import Any

MODULES = ("format.js", "plain.js", "model.js", "render.js", "pages.js",   # dependency order
           "summary.js", "notes.js", "app.js")
_IMPORT = re.compile(r"^import .*;\n", re.M)
_EXPORT = re.compile(r"^export ", re.M)
_STATE = "/*__STATE__*/null"


def _part(name: str) -> str:
    return resources.files("journey.live").joinpath("web", name).read_text(encoding="utf-8")


def bundle_script() -> str:
    """The script modules as one classic script."""
    return "\n".join(_EXPORT.sub("", _IMPORT.sub("", _part(name))) for name in MODULES)


@cache
def _shell() -> str:
    page = _part("page.html")
    for slot, content in (("/*__CSS__*/", _part("style.css")), ("/*__JS__*/", bundle_script())):
        if slot not in page:
            raise RuntimeError(f"the page skeleton has no {slot} slot")
        page = page.replace(slot, content, 1)
    if _STATE not in page:
        raise RuntimeError("the page skeleton has no state slot")
    return page


def build_page(state: dict[str, Any] | None = None) -> str:
    """The live page, or (with `state`) a frozen report with that state inside it."""
    if state is None:
        return _shell()
    return _shell().replace(_STATE, script_safe(json.dumps(state, ensure_ascii=False)), 1)


def script_safe(payload: str) -> str:
    """JSON that can sit inside a <script>. A journey name is text from the web: no "<" is
    left in it (so no "</script>" and no "<!--"), nor the two line separators JavaScript
    once read as line ends. Each is written as its \\u escape, which JSON reads back."""
    return (payload.replace("<", "\\u003c").replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029"))
