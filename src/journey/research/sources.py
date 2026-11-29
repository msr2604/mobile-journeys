"""Checking what research cites. A model that reads the web will sometimes cite a page that
does not say what it claims, so every source comes with the exact words that support the
journey, and code (not a model) opens the page and looks for those words.

The check answers one narrow question per cited page: does it load, and is the quote on it?

- found:       the page loads and the quote is there
- not_found:   the page loads; the quote is not there (or no quote was given)
- unreachable: the page could not be read (down, blocked, not a web page, robots.txt)
- blocked:     the page is on a host research never reads (code hosts, app download
               sites, the app's own source hosts), so it was not opened

It is deliberately conservative about where it goes: http(s) only, public hosts only (no
local, private or carrier-shared addresses), robots.txt respected, a size cap and a
timeout. Redirects are followed by hand, a few at most, and every hop is held to the same
rules before anything is sent to it: a public page that redirects to a private address is
never asked for. Pages are fetched once and their text kept for audit.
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
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from journey import __version__
from journey.book import Book, Checked
from journey.research.prompts import BLOCKED_DOMAINS

log = logging.getLogger(__name__)

USER_AGENT = f"journey/{__version__} (source check)"
TIMEOUT_S = 15
MAX_BYTES = 2_000_000
MAX_HOPS = 5                # redirects followed for one page
REDIRECTS = (301, 302, 303, 307, 308)
HIDDEN = ("script", "style", "noscript")     # elements whose content is not the page's text
SHINGLE = 4                 # words per piece when a quote is matched loosely
LOOSE_SHARE = 0.8           # share of a quote's pieces that must be on the page
PASSAGE_CHARS = 600         # most page text shown back for a quote that was not found
PASSAGE_CONTEXT = 15        # words of context either side of the closest match
ACTOR = "source-check"

Fetch = Callable[[str], str | None]      # page text, or None when it cannot be read

_TAG_NAME = re.compile(r"[a-z]+")
_NOT_WORD = re.compile(r"[^\w]+")
_WORD = re.compile(r"\w+")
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


def nearest_passage(quote: str, text: str, limit: int = PASSAGE_CHARS) -> str:
    """The part of the page that comes closest to `quote`: the run of words as long as the
    quote that shares most words with it, with a little context either side, in the page's
    own words (spacing tidied), at most `limit` characters. With nothing in common, the
    start of the page. One pass over the page, however long it is."""
    spots = list(_WORD.finditer(text))
    if not spots:
        return ""
    want = _words(quote)
    wanted = set(want)
    size = min(max(len(want), 1), len(spots))
    hits = [m.group().lower() in wanted for m in spots]
    score = best = sum(hits[:size])
    start = 0
    for i in range(1, len(spots) - size + 1):
        score += hits[i + size - 1] - hits[i - 1]
        if score > best:
            best, start = score, i
    first = spots[max(0, start - PASSAGE_CONTEXT) if best else 0].start()
    last = spots[min(len(spots) - 1, start + size - 1 + PASSAGE_CONTEXT)].end()
    passage = " ".join(text[first:last].split())
    if len(passage) <= limit:
        return passage
    return passage[:limit].rsplit(" ", 1)[0] + " ..."


def page_text(markup: str) -> str:
    """The text of a page: tags dropped, scripts and styles dropped with their content. One
    pass over the page, however it is written: a page full of unclosed tags costs no more
    than a tidy one."""
    out: list[str] = []
    lower = markup.lower()
    i, n = 0, len(markup)
    while i < n:
        start = markup.find("<", i)
        if start < 0:
            out.append(markup[i:])
            break
        out.append(markup[i:start])
        end = markup.find(">", start + 1)
        if end < 0:                          # a "<" that opens no tag: the rest is text
            out.append(markup[start:])
            break
        out.append(" ")
        i = end + 1
        name = _TAG_NAME.match(lower, start + 1)
        if name is not None and name.group() in HIDDEN:
            close = lower.find("</" + name.group(), i)
            if close < 0:
                break                        # never closed: nothing after it is text
            end = markup.find(">", close)
            i = n if end < 0 else end + 1
    return html.unescape("".join(out))


def _words(text: str) -> list[str]:
    return [w for w in _NOT_WORD.split(text.lower()) if w]


class SourceChecker:
    def __init__(self, fetch: Fetch | None = None, cache_dir: Path | None = None,
                 workers: int = 6) -> None:
        self._fetch = fetch or fetch_public_page
        self._cache_dir = cache_dir
        self._workers = workers
        self._pages: dict[str, str | None] = {}

    def check(self, book: Book, blocked: tuple[str, ...] = ()) -> int:
        """Check every cited page not checked yet. Returns how many were checked.

        A page on a host research never reads (BLOCKED_DOMAINS, and `blocked`: the app's own
        source hosts) is not opened at all; its evidence is marked blocked."""
        hosts = (*BLOCKED_DOMAINS, *blocked)
        todo = {e.source for j in book.journeys for e in j.evidence
                if e.source and e.checked is Checked.NOT_CHECKED}
        fresh = [url for url in todo if url not in self._pages and not on_host(url, hosts)]
        if fresh:
            with ThreadPoolExecutor(max_workers=self._workers) as pool:
                for url, text in zip(fresh, pool.map(self._load, fresh), strict=True):
                    self._pages[url] = text
        for journey in book.journeys:
            # by page and quote: two quotes from one page can have different verdicts
            results = {(e.source, e.quote): self._verdict(e.quote, self._pages.get(e.source),
                                                          on_host(e.source, hosts))
                       for e in journey.evidence
                       if e.source in todo and e.checked is Checked.NOT_CHECKED}
            if results:
                book.set_checks(journey.id, results, ACTOR)
        return len(todo)

    def page(self, url: str) -> str | None:
        """The text of a page this checker already read (None when it was not read or could
        not be). Never fetches: the quote repair works from what the check saw."""
        return self._pages.get(url)

    @staticmethod
    def _verdict(quote: str, text: str | None, blocked: bool = False) -> Checked:
        if blocked:
            return Checked.BLOCKED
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

def on_host(url: str, hosts: tuple[str, ...]) -> bool:
    """`url` is on one of `hosts` or a subdomain of one (`raw.githubusercontent.com` is on
    `githubusercontent.com`)."""
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in (x.lower() for x in hosts) if h)


def is_public_host(host: str) -> bool:
    """True when every address `host` resolves to is on the public internet."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return bool(infos) and all(_public(str(info[4][0])) for info in infos)


def _public(text: str) -> bool:
    try:
        address = ipaddress.ip_address(text.split("%", maxsplit=1)[0])     # no IPv6 zone
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    # is_global is False for private, loopback, link-local, reserved and carrier-shared
    # (100.64.0.0/10) addresses alike
    return address.is_global and not address.is_multicast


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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are not followed for us: each hop is checked first (`_open`)."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


@cache
def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirect,
                                       urllib.request.HTTPSHandler(context=_tls()))


def _may_read(url: str) -> bool:
    parts = urlsplit(url)
    # a redirect to a code host is not followed either
    return (parts.scheme in ("http", "https") and bool(parts.hostname)
            and not on_host(url, BLOCKED_DOMAINS) and is_public_host(parts.hostname or ""))


def _open(url: str, send: Callable[[urllib.request.Request], "urllib.request._UrlopenRet"]
          | None = None) -> "urllib.request._UrlopenRet":
    """Open `url`, following at most MAX_HOPS redirects. Every address, the first and each
    one a redirect names, must be a public web address before a request goes to it."""
    send = send or (lambda request: _opener().open(request, timeout=TIMEOUT_S))
    for _ in range(MAX_HOPS + 1):
        if not _may_read(url):
            raise ValueError("not a public web address")
        request = urllib.request.Request(url, headers={   # noqa: S310
            "User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"})
        try:
            return send(request)
        except urllib.error.HTTPError as err:
            target = err.headers.get("Location") if err.code in REDIRECTS else None
            err.close()
            if not target:
                raise
            url = urljoin(url, target)
    raise ValueError("too many redirects")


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
            kind = response.headers.get_content_type()
            if not (kind.startswith("text/") or kind.endswith(("json", "xml"))):
                return None
            raw = response.read(MAX_BYTES)
            charset = response.headers.get_content_charset() or "utf-8"
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return page_text(raw.decode(charset, errors="replace"))
