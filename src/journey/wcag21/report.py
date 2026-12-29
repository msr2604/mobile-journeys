"""The WCAG 2.1 A and AA report: every rule, what was found against it, and what a person
must still check. A pure function over plain data: it runs no check and calls no model.

It never says an app complies. A machine can show a rule is broken, not that it is met.
"""

import base64
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from html import escape
from typing import Any

from journey.wcag21.criteria import WCAG21_AA, Criterion

PROBLEM, LOOK, CLEAR, BY_HAND = ("Problem found", "Needs a look", "No problem found",
                                 "Check by hand")
ORDER = (PROBLEM, LOOK, CLEAR, BY_HAND)
SHOWN = 5                            # problems shown with a picture under one rule
NOTE = ("This report does not say the app complies with WCAG or with any law. No tool can. "
        "It lists what was found and what a person must still check. Confirm each problem "
        "on a phone before acting on it.")
RULE_BOOK = ("WCAG 2.1 Level A and AA. The U.S. ADA Title II rule (28 CFR 35.200) asks this of "
             "state and local government apps from April 26, 2027 (April 26, 2028 for places "
             "under 50,000 people and special districts).")

Box = tuple[float, float, float, float]          # left, top, width, height: parts of 100


@dataclass(frozen=True, slots=True)
class Picture:
    jpeg: bytes
    box: Box | None = None           # where on the picture the problem is, when known


@dataclass(frozen=True, slots=True)
class Problem:
    """One finding, counted once however many journeys show it."""

    check: str                       # the module it came from
    kind: str
    detail: str
    where: str = ""                  # the screen
    breaks: bool = True              # it breaks the rule; False: a person should judge
    blocks: bool = False             # it stops someone from finishing a task
    by_model: bool = False           # an AI saw it; False: code measured it
    journeys: tuple[str, ...] = ()
    source: Any = None               # what the caller needs to find its picture
    picture: Picture | None = None
    title: str = ""                  # what is wrong, when findings were put together
    screens: tuple[str, ...] = ()    # every screen it was seen on, `where` among them
    others: tuple[str, ...] = ()     # the other findings that are this same problem

    @property
    def rank(self) -> tuple[bool, bool, bool, int]:
        return (not self.breaks, not self.blocks, self.by_model, -len(self.journeys))

    @property
    def wordless(self) -> bool:
        """It is about a text that is only marks, like "![": real, but not the one to show."""
        quoted = re.match(r"“([^”]*)”", self.detail)
        return quoted is not None and re.search(r"\w", quoted[1]) is None


@dataclass(frozen=True, slots=True)
class Row:
    rule: Criterion
    status: str
    problems: tuple[Problem, ...] = ()
    covered_by: tuple[str, ...] = ()
    why: str = ""                    # why a rule some check covers still needs a person


@dataclass(frozen=True, slots=True)
class Report:
    app: str
    platform: str                    # "Android", "iPhone"
    build: str = ""                  # the app version that was walked
    made: str = ""
    journeys: int = 0
    rows: tuple[Row, ...] = ()
    limits: tuple[str, ...] = field(default_factory=tuple)
    merged: bool = False             # repeats were put together: a list of fixes is short

    @property
    def counts(self) -> dict[str, int]:
        return {s: sum(1 for r in self.rows if r.status == s) for s in ORDER}

    @property
    def to_fix(self) -> list[tuple[Problem, str]]:
        """What breaks a rule, the worst first, each once with the rules it breaks."""
        rules: dict[tuple[str, str, str], list[str]] = {}
        found: dict[tuple[str, str, str], Problem] = {}
        for r in self.rows:
            for p in r.problems:
                if p.breaks:
                    found.setdefault((p.check, p.kind, p.detail), p)
                    rules.setdefault((p.check, p.kind, p.detail), []).append(r.rule.id)
        return [(p, ", ".join(rules[k])) for k, p in
                sorted(found.items(), key=lambda one: (one[1].wordless, one[1].rank))]

    def to_dict(self) -> dict[str, Any]:
        def plain(p: Problem) -> dict[str, Any]:
            kept = asdict(replace(p, picture=None, source=None))
            del kept["picture"], kept["source"]
            return kept
        return {"standard": "WCAG 2.1 A and AA", "app": self.app, "platform": self.platform,
                "build": self.build, "made": self.made, "journeys": self.journeys,
                "counts": self.counts, "note": NOTE, "limits": list(self.limits),
                "rows": [{**asdict(r.rule), "status": r.status, "why": r.why,
                          "covered_by": list(r.covered_by),
                          "problems": [plain(p) for p in r.problems]} for r in self.rows]}


Rules = Mapping[str, Mapping[str, tuple[str, ...]]]


def lay_out(problems: Iterable[Problem], rules: Rules, ran: Iterable[str],
            partly: Mapping[str, str] | None = None) -> tuple[Row, ...]:
    """Every rule of WCAG 2.1 A and AA with the problems that bear on it. `rules`: the
    rules each check's kinds of finding bear on. `ran`: the checks that ran in full.
    `partly`: those that ran in part, and how far they got."""
    problems, ran, partly = list(problems), set(ran), dict(partly or {})
    rows = []
    for c in WCAG21_AA:
        covers = tuple(sorted(m for m, kinds in rules.items()
                              if any(c.id in ids for ids in kinds.values())))
        found = varied(p for p in problems if c.id in rules.get(p.check, {}).get(p.kind, ()))
        status = (PROBLEM if any(p.breaks for p in found) else LOOK if found
                  else CLEAR if any(m in ran for m in covers) else BY_HAND)
        short = [m for m in covers if m not in ran]
        why = ("The check for this did not finish: " + ", ".join(
            f"{m} ({partly.get(m, 'not run')})" for m in short) + ".") \
            if covers and short and status in (CLEAR, BY_HAND) else ""
        rows.append(Row(c, status, found, covers, why))
    return tuple(rows)


def varied(problems: Iterable[Problem]) -> tuple[Problem, ...]:
    """The worst first; among equals, one from each screen before a second from any, so the
    few that are shown are different problems. Marks with no word in them come last."""
    seen: dict[tuple[bool, bool, str], int] = {}
    placed = []
    for p in sorted(problems, key=lambda p: p.rank):
        group = (p.breaks, p.blocks, p.where)
        seen[group] = seen.get(group, 0) + 1
        placed.append(((not p.breaks, not p.blocks, p.wordless, seen[group], p.rank), p))
    return tuple(p for _, p in sorted(placed, key=lambda one: one[0]))


def with_pictures(report: Report, picture_of: Callable[[Problem], Picture | None],
                  shown: int = SHOWN) -> Report:
    """The report with a picture on each problem it shows."""
    return replace(report, rows=tuple(
        replace(r, problems=tuple(replace(p, picture=picture_of(p)) if n < shown else p
                                  for n, p in enumerate(r.problems))) for r in report.rows))


def html(report: Report, shown: int = SHOWN) -> str:
    """The report as one HTML file: its pictures are inside it and it loads nothing."""
    counts, title = report.counts, f"{report.app} for {report.platform}: WCAG 2.1 AA report"
    facts = " · ".join(x for x in (f"version {report.build}" if report.build else "",
                                   f"{report.journeys} tasks tried",
                                   f"made {report.made}" if report.made else "") if x)
    tiles = "".join(f'<li class="{_css(s)}"><b>{counts[s]}</b> {s}</li>' for s in ORDER)
    limits = "".join(f"<li>{escape(x)}</li>" for x in report.limits)
    body = "".join(_section(s, [r for r in report.rows if r.status == s], shown)
                   for s in ORDER)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            'img-src data:; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{escape(title)}</title><style>{STYLE}</style></head><body><main>"
            f"<h1>{escape(title)}</h1><p>{escape(facts)}</p>"
            f'<p class="note"><strong>Read this first.</strong> {escape(NOTE)}</p>'
            f'<h2>The {len(report.rows)} rules at a glance</h2><ul class="tiles">{tiles}</ul>'
            f"<p>{escape(RULE_BOOK)}</p>"
            + (f"<h2>Limits of this check</h2><ul>{limits}</ul>" if limits else "")
            + (_to_fix(report) if report.merged else "") + f"{body}</main></body></html>\n")


FIRST = 25                           # fixes listed at the top


def _to_fix(report: Report) -> str:
    """The short list for the people who fix the app."""
    fixes = report.to_fix
    if not fixes:
        return ""
    lines = "".join(
        f"<li><strong>{escape(_said(p.title or p.detail))}</strong><br>"
        f'<span class="why">Rule {rules} · {"seen by AI: confirm it" if p.by_model else "measured"}'
        f" · {_seen(p)}</span></li>" for p, rules in fixes[:FIRST])
    more = len(fixes) - FIRST
    return (f'<h2 class="bad">What to fix ({len(fixes)})</h2><p>The same problem on many '
            "screens is one line here. The details and pictures are under each rule below.</p>"
            f'<ol class="rule fixes">{lines}</ol>'
            + (f"<p>And {more} more, under the rules below.</p>" if more > 0 else ""))


def _seen(p: Problem) -> str:
    def many(n: int, what: str) -> str:
        return f"{n} {what}" + ("" if n == 1 else "s")
    return f"{many(max(1, len(p.screens)), 'screen')}, {many(max(1, len(p.journeys)), 'task')}"


SECTION = {
    PROBLEM: "A check found something that breaks the rule. Confirm it, then fix it.",
    LOOK: "A check found something that may break the rule. A person decides.",
    CLEAR: "The checks for these ran and found nothing. They do not cover the whole rule, so "
           "a person should still try the step given.",
    BY_HAND: "No check settled these. Someone needs to try each one on a phone."}


def _section(status: str, rows: list[Row], shown: int) -> str:
    if not rows:
        return ""
    return (f'<h2 class="{_css(status)}">{status} ({len(rows)})</h2><p>{SECTION[status]}</p>'
            + "".join(_rule(r, shown) for r in rows))


def _rule(r: Row, shown: int) -> str:
    c, more = r.rule, len(r.problems) - shown
    certain = sum(p.breaks for p in r.problems)
    many = (f'<p class="many">{len(r.problems)} different '
            f'{"finding" if len(r.problems) == 1 else "findings"}'
            + (f", {certain} serious" if certain else "")
            + (f". The first {shown} are shown" if more > 0 else "") + ".</p>") \
        if r.problems else ""
    return (f'<section class="rule {_css(r.status)}"><h3>{c.id} {escape(c.name)} '
            f'<small>Level {c.level}</small></h3><p>{escape(c.means)}</p>'
            + (f'<p class="why">{escape(r.why)}</p>' if r.why else "")
            + many + "".join(_problem(p) for p in r.problems[:shown])
            + f'<p class="try"><strong>Try it yourself:</strong> {escape(c.by_hand)}</p>'
            + (f'<p class="why">{escape(c.note)}</p>' if c.note else "") + "</section>")


PLAINLY = {"protan": "red-weak sight", "deutan": "green-weak sight", "tritan": "blue-weak sight"}


def _said(detail: str) -> str:
    """The finding with the names of the kinds of colour blindness in plain words."""
    return re.sub(r"\b(protan|deutan|tritan)\b", lambda m: PLAINLY[m[1]], detail)


def _problem(p: Problem) -> str:
    shot = ""
    if p.picture is not None:
        mark = ""
        if p.picture.box:
            left, top, width, height = p.picture.box
            mark = (f'<span class="box" style="left:{left:.2f}%;top:{top:.2f}%;'
                    f'width:{width:.2f}%;height:{height:.2f}%"></span>')
        data = base64.b64encode(p.picture.jpeg).decode("ascii")
        where = " The place is marked." if mark else ""
        shot = (f'<div class="shot"><img alt="{escape(f"Screen: {p.where}.{where}")}" '
                f'src="data:image/jpeg;base64,{data}">{mark}</div>')
    tags = [("Stops a task", p.blocks), ("Breaks the rule", p.breaks and not p.by_model),
            ("Likely breaks the rule", p.breaks and p.by_model),
            ("May break the rule", not p.breaks),
            ("Seen by AI: confirm it", p.by_model), ("Measured", not p.by_model)]
    many = len(p.journeys)
    seen = (f"{p.journeys[0]}" + (f", and {many - 1} more" if many > 1 else "")) if many else ""
    return (f'<article>{shot}<div><p class="tags">'
            + "".join(f"<span>{t}</span>" for t, on in tags if on)
            + "</p>" + (f"<p><strong>{escape(_said(p.title))}</strong></p>" if p.title else "")
            + f"<p>{escape(_said(p.detail))}</p><p class=\"why\">Screen: {escape(p.where)}"
            + (f"<br>Task: {escape(seen)}" if seen else "")
            + (f"<br>Seen on {len(p.screens)} screens in all" if len(p.screens) > 1 else "")
            + "</p></div></article>")


def _css(status: str) -> str:
    return {PROBLEM: "bad", LOOK: "look", CLEAR: "clear", BY_HAND: "hand"}[status]


def markdown(report: Report) -> str:
    """The rules as a table, without pictures."""
    counts = report.counts
    lines = [f"# {report.app} for {report.platform}: WCAG 2.1 AA report", "", NOTE, "",
             ", ".join(f"{s}: {counts[s]}" for s in ORDER) + ".", "", *_fix_lines(report),
             "| Rule | Level | Result | Findings | First finding | Try it yourself |",
             "|---|---|---|---|---|---|"]
    for r in report.rows:
        first = (r.problems[0].title or r.problems[0].detail) if r.problems else ""
        lines.append(f"| {r.rule.id} {r.rule.name} | {r.rule.level} | {r.status} | "
                     f"{len(r.problems) or ''} | {_cell(first)} | {_cell(r.rule.by_hand)} |")
    return "\n".join([*lines, "", RULE_BOOK, *(f"- {x}" for x in report.limits)]) + "\n"


def _fix_lines(report: Report) -> list[str]:
    fixes = report.to_fix if report.merged else []
    if not fixes:
        return []
    return [f"## What to fix ({len(fixes)})", "",
            *(f"{n}. {_cell(p.title or p.detail)} (rule {rules}; "
              f"{'seen by AI: confirm it' if p.by_model else 'measured'}; {_seen(p)})"
              for n, (p, rules) in enumerate(fixes, 1)), ""]


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "/")


STYLE = """
:root{color-scheme:light;--bad:#a3161a;--look:#7a4b00;--clear:#1c6434;--hand:#2b4a8b}
body{margin:0;background:#f5f6f8;color:#1b1f24;font:16px/1.5 system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:1.7rem;line-height:1.25}h2{margin-top:2.2rem;font-size:1.3rem}
h2.bad{color:var(--bad)}h2.look{color:var(--look)}h2.clear{color:var(--clear)}
h2.hand{color:var(--hand)}h3{margin:0 0 .3rem;font-size:1.05rem}
small{font-weight:400;color:#4d5560}p{margin:.4rem 0}.why{color:#4d5560;font-size:.92rem}
.note{background:#fff7e0;border:1px solid #c9a227;border-radius:8px;padding:12px 14px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;
list-style:none;padding:0}.tiles li{background:#fff;border:1px solid #cfd4da;
border-top:4px solid;border-radius:8px;padding:10px 12px;color:var(--c)}
.tiles .bad{--c:var(--bad)}.tiles .look{--c:var(--look)}.tiles .clear{--c:var(--clear)}
.tiles .hand{--c:var(--hand)}.tiles b{display:block;font-size:1.7rem;line-height:1.2}
.rule{background:#fff;border:1px solid #cfd4da;border-radius:8px;padding:14px 16px;margin:12px 0}
.fixes{padding-left:2.4rem}.fixes li{margin:.5rem 0}
article{display:flex;gap:16px;border-top:1px solid #e3e6ea;padding:12px 0}
article>div:last-child{flex:1;min-width:0;overflow-wrap:anywhere}
.shot{position:relative;flex:0 0 200px;align-self:flex-start}
.shot img{display:block;width:100%;border:1px solid #cfd4da;border-radius:6px}
.box{position:absolute;outline:3px solid #d6005c;outline-offset:2px;border-radius:3px}
.tags span{display:inline-block;margin:0 6px 4px 0;padding:1px 8px;border:1px solid #6b7480;
border-radius:99px;font-size:.82rem}
.try{border-left:4px solid var(--hand);padding-left:10px}
@media(max-width:520px){article{flex-direction:column}.shot{flex-basis:auto;width:200px}}
@media print{body{background:#fff}.rule,article{break-inside:avoid}}
"""
