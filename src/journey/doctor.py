"""`journey doctor`: is this machine ready? Each check says what is wrong and how to fix it."""

import shutil
from dataclasses import dataclass
from urllib.parse import urlsplit

from journey_core.errors import JourneyError
from journey_core.llm.api import AnthropicAPILLM
from journey_core.llm.claude_code import ClaudeCodeLLM, find_claude
from journey_walker.device.android import Adb, AndroidDevice, find_adb, pick_serial

from journey.config import Settings


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str
    note: bool = False           # nothing is wrong, but something is worth knowing


def run_checks(settings: Settings) -> list[Check]:
    return [_claude(settings), _adb(), _signed_out(), _git(), _snapshot(settings),
            telemetry_check(settings)]


def telemetry_check(settings: Settings) -> Check:
    """What journey records of its own use and where it goes (docs/TELEMETRY.md). The
    endpoint is shown by its host only; its headers (a vendor's key) are never shown."""
    level, endpoint = settings.telemetry, settings.otel_endpoint
    where = host_of(endpoint)
    if level == "off":
        detail = "off: nothing is recorded or sent"
    elif level == "local":
        detail = "local: kept in the workspace only, nothing is sent" + (
            f" (an endpoint, {where}, is set but needs level 1 or 2)" if where else "")
    elif where:
        detail = f"level {level}: kept in the workspace and sent to {where}"
    else:
        detail = (f"level {level}: kept in the workspace; nothing is sent until "
                  "JOURNEY_OTEL_ENDPOINT is set")
    return Check("telemetry", True, detail + "; `journey share --preview` shows it",
                 note=True)


def host_of(endpoint: str) -> str:
    """An address's host and port: never its path, query, user or password."""
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return "an address that cannot be read"
    host = parts.hostname or ""
    return f"{host}:{port}" if host and port else host


def _snapshot(settings: Settings) -> Check:
    """Walks that start from a saved emulator state can be compared, and leave nothing
    behind for the next one. Without one, journey still works."""
    name = settings.snapshot
    if not name:
        return Check("snapshot", True, "none set: every walk starts from wherever the "
                     "emulator is. Get the app ready (installed, signed out, past its "
                     "first-launch screens), run `journey snapshot save NAME`, then set "
                     "JOURNEY_SNAPSHOT=NAME", note=True)
    try:
        found = AndroidDevice(adb=Adb(exe=find_adb())).snapshots()
    except JourneyError as err:
        return Check("snapshot", True, f"{name!r} is set; could not ask the emulator "
                     f"whether it exists ({str(err)[:80]})", note=True)
    if name in found:
        return Check("snapshot", True, f"every walk starts from {name!r}")
    return Check("snapshot", False, f"{name!r} is set but the emulator has no such "
                 f"snapshot (it has: {', '.join(found) or 'none'}); save it with "
                 f"`journey snapshot save {name}`")


def _claude(settings: Settings) -> Check:
    if settings.backend == "api":
        ok, why = AnthropicAPILLM(settings.model, settings.effort).status()
        return Check("model (Anthropic API)", ok,
                     f"{why}; {settings.model} at {settings.effort} effort")
    try:
        exe = find_claude()
        ok, why = ClaudeCodeLLM(settings.model, settings.effort, exe=exe).plan_status()
    except JourneyError as err:
        return Check("model (Claude Code)", False, str(err))
    return Check("model (Claude Code)", ok, f"{why}; {settings.model} at {settings.effort} effort")


def _adb() -> Check:
    try:
        adb = Adb(exe=find_adb())
        return Check("phone (adb)", True, f"emulator {pick_serial(adb)} is connected")
    except JourneyError as err:
        # doctor has no --serial: point at the commands that do
        why = str(err).replace("or pass --serial",
                               "(with more than one, pass --serial to run, explore or build)")
        return Check("phone (adb)", False, why)


def _signed_out() -> Check:
    """A walk is meant for a phone with no account on it. One that has an account is not
    refused (an emulator is often signed in to Google to install apps from the store),
    so this is a note, with the risk named and what a walk does about it: it refuses to
    delete or clear, as it does when the accounts cannot be read."""
    try:
        phone = AndroidDevice(adb=Adb(exe=find_adb()))
        kinds = phone.accounts()
    except JourneyError as err:
        return Check("signed out", True, "could not ask the emulator for its accounts "
                     f"({str(err)[:80]}): a walk that cannot read them refuses to delete "
                     "or clear, also from a snapshot", note=True)
    if not kinds:
        return Check("signed out", True, f"{phone.serial} has no account on it")
    count = "an account" if len(kinds) == 1 else f"{len(kinds)} accounts"
    return Check("signed out", True, f"{phone.serial} has {count} on it "
                 f"({', '.join(sorted(set(kinds)))}): an app that signs itself in with it "
                 "is walked signed in, and what the agent saves there is real. Walks "
                 "still run, say so each time, and refuse to delete or clear on this "
                 "phone, also from a snapshot. Remove the account (Settings > Passwords & "
                 "accounts) before saving the snapshot", note=True)


def _git() -> Check:
    found = shutil.which("git")
    return Check("git", bool(found), found or "git was not found (needed to fetch app source)")
