"""An Android emulator (or phone) driven through adb.

Input, screenshots and app control go through plain adb. The element tree is read by a
`TreeReader` (journey.device.reader): a fast helper when the optional package is there,
plain `uiautomator dump` otherwise. No app is ever installed on the device.

Emulators only by default: journey acts inside an app, and a personal phone is not a test
bench. Pass `allow_physical=True` knowingly.
"""

import fcntl
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO

from journey.device import uitree
from journey.device.reader import TreeReader, best_reader
from journey.errors import ConfigError, DeviceError
from journey.screen import Observation

MIN_GAP_S = 1.0             # between inputs: a careful reader's pace, never a flood
KEYBOARD_HIDE_S = 0.5
SETTLE_S = 0.8              # after an input, before looking
KEY_MOVE_END, KEY_DEL = "123", "67"     # Android key codes: cursor to the end, delete back
MAX_CLEAR = 500             # deletes sent to empty one field, at most


def find_adb() -> str:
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
    lines = adb.text("devices").splitlines()[1:]
    ready = [line.split()[0] for line in lines if line.strip().endswith("device")]
    pool = ready if allow_physical else [s for s in ready if s.startswith("emulator-")]
    if len(pool) != 1:
        kind = "device" if allow_physical else "emulator"
        raise ConfigError(f"need exactly one {kind}, found {ready or 'none'}; start one "
                          "emulator or pass --serial")
    return pool[0]


SNAPSHOT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def _check_snapshot_name(name: str) -> None:
    if not SNAPSHOT_NAME.fullmatch(name):
        raise ConfigError(f"{name!r} is not a snapshot name: use letters, digits, dots, "
                          "dashes and underscores")


def escape_input(text: str) -> str:
    """For `adb shell input text`: spaces become %s, shell metacharacters are escaped."""
    return re.sub(r"([\\()<>|;&*~\"'$`!?#\[\]{}])", r"\\\1", text).replace(" ", "%s")


# Where a walk says "this emulator is mine": one file per emulator, locked while a walk
# drives it. In the user's home, not in a workspace, because two workspaces (or two apps in
# one) share the same emulators.
CLAIMS = Path.home() / ".journey" / "devices"


class AndroidDevice:
    def __init__(self, adb: Adb | None = None, serial: str = "", allow_physical: bool = False,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 reader: TreeReader | None = None) -> None:
        self._adb = adb or Adb()
        self.serial = serial or self._adb.serial or pick_serial(self._adb, allow_physical)
        if not allow_physical and not self.serial.startswith("emulator-"):
            raise ConfigError(f"{self.serial} is not an emulator. journey drives emulators "
                              "only: it taps for real, and walks made for accessibility "
                              "change the phone's text size and dark mode")
        self._adb.serial = self.serial
        self._sleep = sleep
        self._clock = clock
        self.reader = reader or best_reader(self._adb, sleep)
        self._last_input: float | None = None
        self._size: tuple[int, int] | None = None
        self._claim: IO[str] | None = None

    def claim(self) -> None:
        """Take this emulator for one walk, until `close()`. Raises ConfigError when
        another journey process is driving it: two walks on one phone press each other's
        screens. The lock is per emulator, whatever the app or the workspace."""
        if self._claim is not None:
            return
        name = re.sub(r"[^\w.-]+", "_", self.serial) + ".lock"
        try:
            CLAIMS.mkdir(parents=True, exist_ok=True)
            handle = (CLAIMS / name).open("w", encoding="utf-8")
        except OSError:                  # a home that cannot be written: this user's temp
            folder = Path(tempfile.gettempdir()) / "journey-devices"
            folder.mkdir(parents=True, exist_ok=True)
            handle = (folder / name).open("w", encoding="utf-8")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise ConfigError(
                f"{self.serial} is being driven by another journey process; wait for it, "
                "stop it with `journey stop`, or name another emulator with --serial"
            ) from None
        self._claim = handle

    # ---- looking -------------------------------------------------------------------
    def observe(self, screenshot: bool = True) -> Observation:
        """One look at the phone. `screenshot=False` is a quick glance: the elements, who
        is in front and where the keyboard is, without the picture (enough to re-check a
        screen before a tap)."""
        xml = self.reader.tree()
        png = b""
        if screenshot:
            png = self._adb.run("exec-out", "screencap", "-p", timeout=30)
            if not png.startswith(b"\x89PNG"):
                raise DeviceError("the device returned no screenshot")
        foreground = self.foreground()
        elements = uitree.in_front(uitree.parse(xml), foreground) if xml else []
        shown, top = self._keyboard()
        return Observation(png=png, elements=tuple(elements), foreground=foreground,
                           size=self.screen_size(), keyboard=shown, keyboard_top=top)

    def close(self) -> None:
        self.reader.close()
        if self._claim is not None:
            fcntl.flock(self._claim, fcntl.LOCK_UN)
            self._claim.close()
            self._claim = None

    def foreground(self) -> str:
        out = self._adb.text("shell", "dumpsys window | grep -m1 mCurrentFocus || true",
                             timeout=10)
        m = re.search(r"mCurrentFocus=Window\{\S+ \S+ ([A-Za-z][\w.]*)(/|\})", out)
        if m:
            return m.group(1)
        out = self._adb.text("shell", "dumpsys", "activity", "activities")
        m = re.search(r"(?:topResumedActivity|mResumedActivity|ResumedActivity)[:=]"
                      r".*?\s([A-Za-z][\w.]*)/", out)
        return m.group(1) if m else ""

    def showing(self, package: str) -> str:
        return self._adb.text("shell", "dumpsys", "activity", "top", timeout=20)

    def screen_size(self) -> tuple[int, int]:
        if self._size is None:
            m = re.search(r"(\d+)x(\d+)", self._adb.text("shell", "wm", "size"))
            if not m:
                raise DeviceError("could not read the screen size")
            self._size = (int(m.group(1)), int(m.group(2)))
        return self._size

    def keyboard_shown(self) -> bool:
        return self._keyboard()[0]

    def _keyboard(self) -> tuple[bool, int]:
        """Whether the on-screen keyboard is up, and where it begins: the top of the part
        of its window that takes touches, in pixels (0 when the phone does not say)."""
        try:
            out = self._adb.text("shell", "dumpsys window InputMethod | grep -m3 -E "
                                 "'touchable region=|isVisible=|isOnScreen=' || true",
                                 timeout=10)
        except DeviceError:
            return False, 0
        shown = "isVisible=true" in out or "isOnScreen=true" in out
        m = re.search(r"touchable region=SkRegion\(\((\d+),(\d+),(\d+),(\d+)\)", out)
        return shown, int(m.group(2)) if shown and m else 0

    # ---- raw input (the executor asks the guard before calling any of these) ---------
    def _input(self, *args: str) -> None:
        if self._last_input is not None:
            wait = MIN_GAP_S - (self._clock() - self._last_input)
            if wait > 0:
                self._sleep(wait)
        self._adb.text("shell", "input", *args)
        self._last_input = self._clock()
        self._sleep(SETTLE_S)

    def tap(self, x: int, y: int) -> None:
        self._input("tap", str(x), str(y))

    def long_press(self, x: int, y: int) -> None:
        self._input("swipe", str(x), str(y), str(x), str(y), "800")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 400) -> None:
        self._input("swipe", str(x1), str(y1), str(x2), str(y2), str(ms))

    def type_text(self, text: str) -> None:
        self._input("text", escape_input(text))

    def clear_text(self, chars: int) -> None:
        """The cursor to the end of the field, then one delete per character: plain key
        events every Android version knows (a select-all key combination does not exist
        before Android 13)."""
        count = max(0, min(chars, MAX_CLEAR))
        self._input("keyevent", KEY_MOVE_END, *([KEY_DEL] * count))

    def press_back(self) -> None:
        self._input("keyevent", "4")

    def press_enter(self) -> None:
        self._input("keyevent", "66")

    # ---- system settings a walk can be made under (journey.device.conditions) -------
    def get_setting(self, namespace: str, key: str) -> str:
        """A system setting's value; "" when it is not set."""
        value = self._adb.text("shell", "settings", "get", namespace, key).strip()
        return "" if value == "null" else value

    def put_setting(self, namespace: str, key: str, value: str) -> None:
        """Set a system setting; "" puts it back to "not set"."""
        if value == "":
            self._adb.text("shell", "settings", "delete", namespace, key)
            if self.get_setting(namespace, key):         # some settings cannot be deleted
                raise DeviceError(f"{namespace} {key} could not be unset")
        else:
            self._adb.text("shell", "settings", "put", namespace, key, value)

    def night_mode(self) -> str:
        """Dark mode: "yes", "no" or "auto"."""
        out = self._adb.text("shell", "cmd", "uimode", "night")
        m = re.search(r"Night mode:\s*(\w+)", out)
        return m.group(1).lower() if m else ""

    def set_night_mode(self, value: str) -> None:
        self._adb.text("shell", "cmd", "uimode", "night", value)

    def phone_language(self) -> str:
        """The phone's own language ("en-US"): the first of the languages it is set to,
        else the one it was built with. "" when none can be read."""
        listed = self.get_setting("system", "system_locales")
        if listed.split(",")[0].strip():
            return listed.split(",")[0].strip()
        for prop in ("persist.sys.locale", "ro.product.locale"):
            value = self._adb.text("shell", "getprop", prop).strip()
            if value:
                return value
        return ""

    def app_language(self, package: str) -> str | None:
        """The languages one app is set to show ("fr", "fr,en"; "" when it follows the
        phone). None when the phone cannot say (Android before 13)."""
        try:
            out = self._adb.text("shell", "cmd", "locale", "get-app-locales", package)
        except DeviceError:
            return None
        m = re.search(r"are \[(.*)\]", out)
        return m.group(1).strip() if m else None

    def set_app_language(self, package: str, tags: str) -> None:
        """Set one app's language by its tag ("fr", "ar"); "" makes it follow the phone
        again. Only that app changes; the phone's own language is left alone."""
        args = ["shell", "cmd", "locale", "set-app-locales", package]
        self._adb.text(*args, *(["--locales", tags] if tags else []))

    def hide_keyboard(self) -> bool:
        """The keyboard covers the lower half: a swipe there lands on keys, not the list."""
        if not self.keyboard_shown():
            return False
        self.press_back()
        self._sleep(KEYBOARD_HIDE_S)
        return True

    # ---- the app -------------------------------------------------------------------
    def launch(self, package: str) -> None:
        self._adb.text("shell", "monkey", "-p", package, "-c",
                       "android.intent.category.LAUNCHER", "1")
        self._sleep(2.0)

    def stop(self, package: str) -> None:
        self._adb.text("shell", "am", "force-stop", package)

    def installed(self, package: str) -> bool:
        """The package itself is installed: not one whose name merely begins with it."""
        listed = self._adb.text("shell", "pm", "list", "packages", package)
        return f"package:{package}" in listed.split()

    def app_version(self, package: str) -> str:
        out = self._adb.text("shell", "dumpsys", "package", package)
        m = re.search(r"versionName=(\S+)", out)
        return m.group(1) if m else ""

    # ---- emulator snapshots: every run can start from the same clean state -----------
    def save_snapshot(self, name: str) -> None:
        """Save the emulator as it is now under `name` (replacing a snapshot of that
        name). Walks that start from it get this state back each time."""
        _check_snapshot_name(name)
        out = self._adb.text("emu", "avd", "snapshot", "save", name, timeout=300)
        if "KO" in out:
            raise DeviceError(f"snapshot {name!r} could not be saved: {out.strip()[:120]}")

    def snapshots(self) -> list[str]:
        """The names of the emulator's saved snapshots."""
        out = self._adb.text("emu", "avd", "snapshot", "list", timeout=60)
        return [m.group(1) for m in re.finditer(r"^\S+\s+(\S+)\s+\d", out, re.MULTILINE)]

    def load_snapshot(self, name: str) -> None:
        _check_snapshot_name(name)
        out = self._adb.text("emu", "avd", "snapshot", "load", name, timeout=180)
        if "KO" in out:
            raise DeviceError(f"snapshot {name!r} could not be loaded: {out.strip()[:120]}")
        self._adb.run("wait-for-device", timeout=60)
        deadline = self._clock() + 60
        while self._clock() < deadline:
            if self._adb.text("shell", "getprop", "sys.boot_completed").strip() == "1":
                return
            self._sleep(1)
        raise DeviceError("the emulator did not come back after loading the snapshot")
