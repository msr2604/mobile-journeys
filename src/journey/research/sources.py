"""Checking what research cites. A model that reads the web will sometimes cite a page that
does not say what it claims, so every source comes with the exact words that support the
journey, and code (not a model) opens the page and looks for those words.

The check answers one narrow question per cited page: does it load, and is the quote on it?

- found:       the page loads and the quote is there
- not_found:   the page loads; the quote is not there (or no quote was given)
- unreachable: the page could not be read (down, blocked, not a web page, robots.txt)

It is deliberately conservative about where it goes: http(s) only, public hosts only (no
local or private addresses, checked again after redirects), robots.txt respected, a size
cap and a timeout. Pages are fetched once and their text kept for audit.
"""

import hashlib
import html
import importlib
import importlib.util
import ipaddress
import logging
import re
import socket
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from journey import __version__
from journey.book import Book, Checked

log = logging.getLogger(__name__)

USER_AGENT = f"journey/{__version__} (source check)"
TIMEOUT_S = 15
MAX_BYTES = 2_000_000
SHINGLE = 4                 # words per piece when a quote is matched loosely
LOOSE_SHARE = 0.8           # share of a quote's pieces that must be on the page
ACTOR = "source-check"

Fetch = Callable[[str], str | None]      # page text, or None when it cannot be read

_TAG = re.compile(r"<(script|style|noscript)\b.*?</\1>|<[^>]+>", re.S | re.I)
_NOT_WORD = re.compile(r"[^\w]+")
_robots: dict[str, RobotFileParser | None] = {}


def quote_on_page(quote: str, text: str) -> bool:
    """The quote is on the page: exactly (ignoring case, spacing and punctuation), or with
    most of its word runs present (pages reflow, add links and smart quotes)."""
    want, have = _words(quote), _words(text)
    if not want:
        return False
    if " ".join(want) in " ".join(have):
        return True
    if len(want) < SHINGLE:
        return False
    page = {tuple(have[i:i + SHINGLE]) for i in range(len(have) - SHINGLE + 1)}
    pieces = [tuple(want[i:i + SHINGLE]) for i in range(len(want) - SHINGLE + 1)]
    return sum(1 for p in pieces if p in page) >= LOOSE_SHARE * len(pieces)


def page_text(markup: str) -> str:
    return html.unescape(_TAG.sub(" ", markup))


def _words(text: str) -> list[str]:
    return [w for w in _NOT_WORD.split(text.lower()) if w]


class SourceChecker:
    def __init__(self, fetch: Fetch | None = None, cache_dir: Path | None = None,
                 workers: int = 6) -> None:
        self._fetch = fetch or fetch_public_page
        self._cache_dir = cache_dir
        self._workers = workers
        self._pages: dict[str, str | None] = {}

    def check(self, book: Book) -> int:
        """Check every cited page not checked yet. Returns how many were checked."""
        todo = {e.source for j in book.journeys for e in j.evidence
                if e.source and e.checked is Checked.NOT_CHECKED}
        fresh = [url for url in todo if url not in self._pages]
        if fresh:
            with ThreadPoolExecutor(max_workers=self._workers) as pool:
                for url, text in zip(fresh, pool.map(self._load, fresh), strict=True):
                    self._pages[url] = text
        for journey in book.journeys:
            results = {e.source: self._verdict(e.quote, self._pages.get(e.source))
                       for e in journey.evidence
                       if e.source in todo and e.checked is Checked.NOT_CHECKED}
            if results:
                book.set_checks(journey.id, results, ACTOR)
        return len(todo)

    @staticmethod
    def _verdict(quote: str, text: str | None) -> Checked:
        if text is None:
            return Checked.UNREACHABLE
        return Checked.FOUND if quote_on_page(quote, text) else Checked.NOT_FOUND

    def _load(self, url: str) -> str | None:
        cached = self._cache_file(url)
        if cached is not None and cached.is_file():
            return cached.read_text(encoding="utf-8")
        try:
            text = self._fetch(url)
        except Exception as err:
            log.debug("source check could not read %s: %s", url, err)
            text = None
        if text is not None and cached is not None:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_text(text, encoding="utf-8")
        return text

    def _cache_file(self, url: str) -> Path | None:
        if self._cache_dir is None:
            return None
        name = hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:20]
        return self._cache_dir / f"{name}.txt"


# ---- fetching -------------------------------------------------------------------------

def is_public_host(host: str) -> bool:
    """True when every address `host` resolves to is on the public internet."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (address.is_private or address.is_loopback or address.is_link_local
                or address.is_reserved or address.is_multicast or address.is_unspecified):
            return False
    return bool(infos)


@cache
def _tls() -> ssl.SSLContext:
    """Certificate checking that works where Python ships without a certificate store (the
    python.org build on macOS): the system store, else certifi, else the OS bundle."""
    context = ssl.create_default_context()
    if context.cert_store_stats()["x509_ca"]:
        return context
    if importlib.util.find_spec("certifi") is not None:
        return ssl.create_default_context(cafile=importlib.import_module("certifi").where())
    bundle = Path("/etc/ssl/cert.pem")
    return ssl.create_default_context(cafile=str(bundle)) if bundle.is_file() else context


def _open(url: str) -> "urllib.request._UrlopenRet":
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,  # noqa: S310
                                                   "Accept": "text/html,text/plain;q=0.9"})
    return urllib.request.urlopen(request, timeout=TIMEOUT_S, context=_tls())  # noqa: S310


def _allowed_by_robots(url: str) -> bool:
    parts = urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    if root not in _robots:
        parser: RobotFileParser | None = RobotFileParser()
        try:
            with _open(root + "/robots.txt") as response:
                lines = response.read(MAX_BYTES).decode("utf-8", errors="replace").splitlines()
            if parser is not None:
                parser.parse(lines)
        except (urllib.error.URLError, OSError, ValueError):
            parser = None                # no readable robots.txt: nothing forbids the page
        _robots[root] = parser
    rules = _robots[root]
    return rules is None or rules.can_fetch(USER_AGENT, url)


def fetch_public_page(url: str) -> str | None:
    """The text of a public web page, or None when it must not or cannot be read."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    if not is_public_host(parts.hostname) or not _allowed_by_robots(url):
        return None
    try:
        with _open(url) as response:
            final = urlsplit(response.geturl())
            if final.scheme not in ("http", "https") or not final.hostname \
                    or not is_public_host(final.hostname):
                return None              # redirected somewhere it should not read
            kind = response.headers.get_content_type()
            if not (kind.startswith("text/") or kind.endswith(("json", "xml"))):
                return None
            raw = response.read(MAX_BYTES)
            charset = response.headers.get_content_charset() or "utf-8"
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return page_text(raw.decode(charset, errors="replace"))
