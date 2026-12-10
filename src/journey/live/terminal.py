"""The same live picture as the dashboard, as plain text for a terminal."""

import re
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from journey.live.feed import STOPPED

MARK = {"proposed": "·", "walking": "▶", "completed": "✓", "unverified": "?", "partial": "~",
        "blocked": "■",
        "not_found": "✗", "out_of_scope": "–", "removed": " "}


def local_time(at: str) -> str:
    """A stored UTC timestamp as a clock time in this machine's time zone."""
    try:
        when = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return at[11:19]
    return when.astimezone().strftime("%H:%M:%S")


SLOW_READ_S = 3.0        # a read of the phone's screen this slow (median) is worth a word


STEP_MARK = {"done": "✓", "now": "▶", "todo": "○"}
ENDED = {"done": "finished", "paused": "paused at the plan's limit", "failed": "failed",
         "stopped": "stopped by a person", "died": "stopped unexpectedly"}


def now_lines(activity: dict[str, Any] | None) -> list[str]:
    """What the command working on the app is doing: one line, then one per step. Nothing
    for a command that finished well; one line for one that did not."""
    if not activity:
        return []
    running = activity.get("state") == "running"
    if not running and activity.get("state") == "done":
        return []
    steps = activity.get("steps", [])
    head = f"  now: {activity.get('title', '')}" if running else (
        f"  last: {activity.get('title', '')} {ENDED.get(activity.get('state', ''), '')}"
        + (f" ({activity['outcome']})" if activity.get("outcome") else ""))
    lines = [head + (" (stop requested)" if activity.get("stop_requested") else "")]
    for step in steps:
        count = (f" {step['done']} of {step['total']}" if step.get("total")
                 else f" {step['done']} so far" if step.get("done") else "")
        item = f"; now: {step['item']}" if step.get("status") == "now" and step.get("item") else ""
        lines.append(f"    {STEP_MARK.get(step.get('status', ''), '○')} {step.get('label', '')}"
                     + (count if step.get("status") != "todo" else "") + item)
    return lines


def render(state: dict[str, Any], width: int = 100) -> str:
    """The picture as lines of text. Names and notes come from the web and the app, so no
    control character in them reaches the terminal (none can set the title, move the
    cursor or write the clipboard)."""
    return CONTROL.sub("", _lines(state, width))


CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")    # all but the line end


def _lines(state: dict[str, Any], width: int) -> str:
    app, book = state["app"], state.get("book")
    lines = [f"{app['name']} ({app['platform']})"]
    if not book:
        other = "" if app["platform"] == "android" else f" --platform {app['platform']}"
        return f"{lines[0]}\n  no journeys yet: run `journey research {app['id']}{other}`"
    phase = book.get("phase", "")
    detail = book.get("phase_detail", "")
    lines.append(f"  phase: {phase}" + (f" - {detail}" if detail else ""))
    lines += now_lines(state.get("activity"))
    counts = ", ".join(f"{n} {status}" for status, n in sorted(book.get("counts", {}).items()))
    lines.append(f"  journeys: {counts or 'none'}")
    source, coverage = state.get("source"), state.get("coverage")
    if source:
        lines.append(f"  source: {source['screens_in_scope']} screens and "
                     f"{source['paths_in_scope']} paths in scope "
                     f"({source['screens_sign_in']} screens need sign-in, "
                     f"{source.get('screens_safety', 0)} are behind a safety limit"
                     + (f", {source['screens_unseen']} are screens the referee cannot "
                        "tell apart" if source.get("screens_unseen") else "") + ")")
    if not source and (state.get("app") or {}).get("has_source") is False:
        lines.append("  coverage: unavailable (no source code for this app, so there is no "
                     "list of screens to measure against)")
    if coverage:
        walks = coverage.get("walks", 1)
        lines.append(f"  covered{f' across {walks} walks' if walks > 1 else ''}: "
                     f"{coverage['screens_reached']}/{coverage['screens_in_scope']} "
                     f"screens ({coverage['screen_share']:.0%}), "
                     f"{coverage['paths_covered']}/{coverage['paths_in_scope']} paths "
                     f"({coverage['path_share']:.0%})"
                     + (f"; {len(coverage['reached_by_text'])} screens seen by their own words"
                        if coverage.get("reached_by_text") else ""))
    reads = (state.get("run") or {}).get("screen_reads")
    if reads and reads.get("reads"):
        lines.append(f"  reading the screen: {reads['median_s']:.1f} s a read (slowest 1 in "
                     f"10: {reads['p90_s']:.1f} s)" + (
                         "; slow: something else may be keeping this computer busy"
                         if reads["median_s"] > SLOW_READ_S else ""))
    lines += stop_lines(book.get("journeys", []))
    lines.append("")
    for j in book.get("journeys", []):
        if j["status"] == "removed":
            continue
        shots = f" [{len(j['shots'])} shots]" if j.get("shots") else ""
        origin = " (found in app)" if j.get("origin") == "explorer" else ""
        line = (f"  {MARK.get(j['status'], '?')} {j['importance']:.2f}  {j['name']}"
                f"{origin}{shots}  {j['status']}" + stopped_by(j))
        ident = f"  id: {j['id']}"           # what `--journey` takes: always shown whole
        lines.append(line[:max(width - len(ident), 0)] + ident)
    feed = state.get("feed", [])[-6:]
    if feed:
        lines.append("")
        lines.append("  latest:")
        lines += [f"    {local_time(row['at'])} {row['title']}"[:width] for row in feed]
    return "\n".join(lines)


def stopped_by(journey: dict[str, Any]) -> str:
    """Why a walk stopped short, as words for the end of its line ("" when it did not)."""
    reason = journey.get("stopped_by", "")
    if not reason:
        return ""
    note = journey.get("stop_note", "")
    return f" ({STOPPED.get(reason, reason)}" + (f": {note}" if note else "") + ")"


def stop_lines(journeys: list[dict[str, Any]]) -> list[str]:
    """One line counting the walks that stopped short, by reason, most first."""
    counted = Counter(j["stopped_by"] for j in journeys
                      if j.get("stopped_by") and j.get("status") != "removed")
    if not counted:
        return []
    return ["  stopped short: " + ", ".join(f"{STOPPED.get(reason, reason)} {n}"
                                            for reason, n in counted.most_common())]


def watch(get_state: Callable[[], dict[str, Any]], every: float = 2.0,
          out: Callable[[str], None] = print,
          sleep: Callable[[float], None] = time.sleep) -> None:
    """Redraw until Ctrl-C."""
    try:
        while True:
            out("\x1b[2J\x1b[H" + render(get_state()))
            sleep(every)
    except KeyboardInterrupt:
        return
