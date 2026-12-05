"""An Android emulator (or phone) driven through adb.

Input, screenshots and app control go through plain adb (`adb.py`). The element tree is
read by a `TreeReader` (`reader.py`): a fast helper when the optional package is there,
plain `uiautomator dump` otherwise, and turned into elements by `uitree.py`. Which code
screens are in front is read by `showing.py`, and the settings a walk is made under are
changed by `settings.py`; the app's own data is cleared by `appdata.py`. No app is ever
installed on the device.

Emulators only by default: journey acts inside an app, and a personal phone is not a test
bench. Pass `allow_physical=True` knowingly.
"""

import fcntl
import re
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO

from journey.device.android import appdata, settings, uitree
from journey.device.android.adb import Adb, pick_serial
from journey.device.android.reader import TreeReader, best_reader
from journey.device.android.showing import parse_showing
from journey.errors import ConfigError, DeviceError
from journey.screen import Observation

MIN_GAP_S = 1.0             # between inputs: a careful reader's pace, never a flood
KEYBOARD_HIDE_S = 0.5
SETTLE_S = 0.8              # after an input, before looking
KEY_MOVE_END, KEY_DEL = "123", "67"     # Android key codes: cursor to the end, delete back
MAX_CLEAR = 500             # deletes sent to empty one field, at most


SNAPSHOT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def _check_snapshot_name(name: str) -> None:
    if not SNAPSHOT_NAME.fullmatch(name):
        raise ConfigError(f"{name!r} is not a snapshot name: use letters, digits, dots, "
                          "dashes and underscores")


def escape_input(text: str) -> str:
    """For `adb shell input text`: spaces become %s, shell metacharacters are escaped."""
    return re.sub(r"([\\()<>|;&*~\"'$`!?#\[\]{}])", r"\\\1", text).replace(" ", "%s")


def parse_density(out: str) -> float | None:
    """dp per pixel from `wm density`'s output ("Physical density: 420", and "Override
    density: 440" when one is set, which wins). None when no density is in it."""
    found = {kind.lower(): int(dpi) for kind, dpi in
             re.findall(r"(Physical|Override) density:\s*(\d+)", out)}
    dpi = found.get("override") or found.get("physical")
    return 160 / dpi if dpi else None


def parse_accounts(out: str) -> tuple[str, ...]:
    """The kind of each account in `dumpsys account`'s output ("Account {name=...,
    type=com.google}"), one per account. Their names are left out on purpose: an e-mail
    address is not journey's to keep. Accounts that are counted but not listed in a form
    this knows come back as "unknown". An account named twice in the output counts once."""
    found = set(re.findall(r"Account \{([^}\n]*)\btype=([\w.\-]+)\}", out))
    if found:
        return tuple(sorted(kind for _, kind in found))
    counted = sum(int(n) for n in re.findall(r"(?m)^\s*Accounts: (\d+)", out))
    return ("unknown",) * counted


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
        self._units: float | None = None         # dp per pixel, once read
        self._units_read = False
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
        everything = uitree.parse(xml) if xml else []
        overlays = uitree.over(everything, foreground)
        elements = uitree.in_front(everything, foreground)
        # a keyboard that could not be read counts as up, its place not known: the guard
        # then keeps off the lower half for this look
        shown, top = self._keyboard() or (True, 0)
        return Observation(png=png, elements=tuple(elements), foreground=foreground,
                           size=self.screen_size(), keyboard=shown, keyboard_top=top,
                           units_per_pixel=self.units_per_pixel(),
                           overlays=tuple(overlays))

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

    def showing(self, package: str) -> tuple[str, ...]:
        """The app's code screens in front, outermost first (`showing.py`)."""
        dump = self._adb.text("shell", "dumpsys", "activity", "top", timeout=20)
        return parse_showing(dump, package)

    def screen_size(self) -> tuple[int, int]:
        if self._size is None:
            m = re.search(r"(\d+)x(\d+)", self._adb.text("shell", "wm", "size"))
            if not m:
                raise DeviceError("could not read the screen size")
            self._size = (int(m.group(1)), int(m.group(2)))
        return self._size

    def units_per_pixel(self) -> float | None:
        """dp per pixel: 160 / the screen's density in dpi (`wm density`; an override, when
        one is set, is what apps lay out with). Read once; None when the phone does not say."""
        if not self._units_read:
            try:
                self._units = parse_density(self._adb.text("shell", "wm", "density", timeout=10))
            except DeviceError:
                self._units = None
            self._units_read = True
        return self._units

    def keyboard_shown(self) -> bool:
        """The keyboard is known to be up (not: it could not be read)."""
        return (self._keyboard() or (False, 0))[0]

    def _keyboard(self) -> tuple[bool, int] | None:
        """Whether the on-screen keyboard is up, and where it begins: the top of the part
        of its window that takes touches, in pixels (0 when the phone does not say). None
        when the phone did not answer."""
        try:
            out = self._adb.text("shell", "dumpsys window InputMethod | grep -m3 -E "
                                 "'touchable region=|isVisible=|isOnScreen=' || true",
                                 timeout=10)
        except DeviceError:
            return None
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

    # ---- system settings a walk can be made under (journey.device.android.settings) --
    def get_setting(self, namespace: str, key: str) -> str:
        return settings.get_setting(self._adb, namespace, key)

    def put_setting(self, namespace: str, key: str, value: str) -> None:
        settings.put_setting(self._adb, namespace, key, value)

    def night_mode(self) -> str:
        return settings.night_mode(self._adb)

    def set_night_mode(self, value: str) -> None:
        settings.set_night_mode(self._adb, value)

    def phone_language(self) -> str:
        return settings.phone_language(self._adb)

    def app_language(self, package: str) -> str | None:
        return settings.app_language(self._adb, package)

    def set_app_language(self, package: str, tags: str) -> None:
        settings.set_app_language(self._adb, package, tags)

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

    def granted_permissions(self, package: str) -> tuple[str, ...]:
        """The runtime permissions `package` holds now (`appdata.py`)."""
        return appdata.granted_permissions(self._adb, package)

    def clear_app_data(self, package: str, grant: tuple[str, ...] = ()) -> None:
        """Delete `package`'s own data on this emulator, as a fresh install has it, and
        grant it the runtime permissions `grant` again (`appdata.py`). Only the app under
        test, and only after the guard said so (journey.pipeline)."""
        appdata.clear(self._adb, package, grant)

    def accounts(self) -> tuple[str, ...]:
        """The kind of each account the phone is signed in to ("com.google"); () when it
        has none. A walk is meant for a phone with none (`parse_accounts`)."""
        return parse_accounts(self._adb.text("shell", "dumpsys", "account", timeout=20))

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
