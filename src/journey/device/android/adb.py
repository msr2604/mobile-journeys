"""adb itself: find it, run it for one device, and pick the one emulator to drive.

Every other Android file speaks to the phone through `Adb` (or something shaped like it,
`AdbRunner`), so tests can hand them a fake that answers like a phone would.
"""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Protocol

from journey.errors import ConfigError, DeviceError


class AdbRunner(Protocol):
    """What the Android files need from adb: run a command, get its text back."""

    serial: str

    def text(self, *args: str, timeout: float = 30) -> str: ...


def find_adb() -> str:
    """Where adb is: on the PATH, or in the usual Android SDK folders."""
    found = shutil.which("adb")
    if found:
        return found
    for sdk in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"),
                str(Path.home() / "Library/Android/sdk"), str(Path.home() / "Android/Sdk")):
        if sdk and (Path(sdk) / "platform-tools" / "adb").exists():
            return str(Path(sdk) / "platform-tools" / "adb")
    raise ConfigError("adb was not found; install the Android platform tools")


class Adb:
    """Runs adb for one device. Tests replace it with a fake."""

    def __init__(self, serial: str = "", exe: str | None = None) -> None:
        self.exe = exe or find_adb()
        self.serial = serial

    def run(self, *args: str, timeout: float = 30) -> bytes:
        cmd = [self.exe, *(["-s", self.serial] if self.serial else []), *args]
        try:
            done = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            raise DeviceError(f"adb {' '.join(args)[:80]}: no answer in {timeout:g} s") from None
        except OSError as gone:                  # adb itself is gone or cannot start
            raise DeviceError(f"adb could not be run: {gone}") from None
        if done.returncode:
            err = done.stderr.decode(errors="ignore").strip()[:200]
            raise DeviceError(f"adb {' '.join(args)[:80]}: {err}")
        return done.stdout

    def text(self, *args: str, timeout: float = 30) -> str:
        return self.run(*args, timeout=timeout).decode(errors="ignore")


def pick_serial(adb: Adb, allow_physical: bool = False) -> str:
    """The one emulator that is ready (or the one device, with `allow_physical`)."""
    lines = adb.text("devices").splitlines()[1:]
    ready = [line.split()[0] for line in lines if line.strip().endswith("device")]
    pool = ready if allow_physical else [s for s in ready if s.startswith("emulator-")]
    if len(pool) != 1:
        kind = "device" if allow_physical else "emulator"
        raise ConfigError(f"need exactly one {kind}, found {ready or 'none'}; start one "
                          "emulator or pass --serial")
    return pool[0]
