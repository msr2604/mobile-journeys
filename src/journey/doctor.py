"""`journey doctor`: is this machine ready? Each check says what is wrong and how to fix it."""

import shutil
from dataclasses import dataclass

from journey.config import Settings
from journey.device.android import Adb, find_adb, pick_serial
from journey.errors import JourneyError
from journey.llm.api import AnthropicAPILLM
from journey.llm.claude_code import ClaudeCodeLLM, find_claude


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str


def run_checks(settings: Settings) -> list[Check]:
    return [_claude(settings), _adb(), _git()]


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
        return Check("phone (adb)", False, str(err))


def _git() -> Check:
    found = shutil.which("git")
    return Check("git", bool(found), found or "git was not found (needed to fetch app source)")
