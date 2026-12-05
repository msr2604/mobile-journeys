"""How the screen's element tree is read. Two ways, one interface.

- `DumpReader`: `uiautomator dump` through adb. Needs nothing installed anywhere, and is
  slow: every read starts a process on the device and waits for the screen to go idle.
- `HelperReader`: the uiautomator2 helper. It keeps one accessibility connection open on
  the device, so a read takes a fraction of the time. It needs the optional `uiautomator2`
  package on this machine and pushes one helper file to the device's temp folder, which
  `close()` removes again.

`best_reader` picks the helper when the package is installed and falls back to the dump
otherwise. If the helper stops answering mid-run (an emulator snapshot load kills it), the
reader reconnects once and then hands over to the dump reader for good: a slower run beats
a dead one.
"""

import importlib
import importlib.util
import logging
from collections.abc import Callable
from typing import Any, Protocol

from journey.device.android.adb import AdbRunner
from journey.errors import DeviceError

log = logging.getLogger(__name__)

DUMP_PATH = "/sdcard/journey_window.xml"
DUMP_TRIES = 3
# The helper stops at 50 levels unless told: a deeply nested screen (React Native, Compose)
# would lose its innermost controls, and the guard cannot judge what is not in the tree.
MAX_DEPTH = 500
HELPER_FILES = ("/data/local/tmp/u2.jar", "/data/local/tmp/u2")


class TreeReader(Protocol):
    name: str

    def tree(self) -> str:
        """The screen as UiAutomator XML, or "" when it could not be read."""
        ...

    def close(self) -> None: ...


class DumpReader:
    name = "uiautomator dump"

    def __init__(self, adb: AdbRunner, sleep: Callable[[float], None]) -> None:
        self._adb = adb
        self._sleep = sleep

    def tree(self) -> str:
        """`uiautomator dump` can fail ("could not get idle state") and still exit 0, so
        the old file is removed first and a failed dump is retried, never reused."""
        for _ in range(DUMP_TRIES):
            self._adb.text("shell", "rm", "-f", DUMP_PATH)
            try:
                out = self._adb.text("shell", "uiautomator", "dump", DUMP_PATH, timeout=40)
            except DeviceError:
                out = ""
            if "dumped to" in out or "hierarchy" in out.lower() or "hierchary" in out:
                return self._adb.text("exec-out", "cat", DUMP_PATH)
            self._sleep(0.5)
        return ""                         # an animated screen: the screenshot still shows it

    def close(self) -> None:
        return None


class HelperReader:
    name = "uiautomator2 helper"

    def __init__(self, adb: AdbRunner, fallback: TreeReader,
                 connect: Callable[[str], Any] | None = None) -> None:
        self._adb = adb
        self._fallback = fallback
        self._connect = connect or _connect
        self._helper: Any = None
        self._gave_up = False

    def tree(self) -> str:
        if self._gave_up:
            return self._fallback.tree()
        for attempt in (1, 2):
            try:
                if self._helper is None:
                    self._helper = self._connect(self._adb.serial)
                xml = self._helper.dump_hierarchy(compressed=False, max_depth=MAX_DEPTH)
                if isinstance(xml, str) and xml.strip():
                    return xml
                raise DeviceError("the helper returned an empty screen")
            except Exception as err:
                log.warning("screen helper failed (try %d): %s", attempt, err)
                self._helper = None          # reconnect once: a snapshot load kills it
        log.warning("screen helper is gone; reading with %s from now on", self._fallback.name)
        self._gave_up = True
        self.name = self._fallback.name
        return self._fallback.tree()

    def close(self) -> None:
        """Stop the helper and remove what it put on the device."""
        if self._helper is not None:
            try:
                self._helper.stop_uiautomator()
            except Exception as err:
                log.debug("stopping the screen helper: %s", err)
            self._helper = None
        try:
            self._adb.text("shell", "rm", "-rf", *HELPER_FILES)
        except DeviceError as err:
            log.debug("removing the screen helper's files: %s", err)


def helper_available() -> bool:
    return importlib.util.find_spec("uiautomator2") is not None


def _connect(serial: str) -> Any:
    return importlib.import_module("uiautomator2").connect(serial)


def best_reader(adb: AdbRunner, sleep: Callable[[float], None]) -> TreeReader:
    dump = DumpReader(adb, sleep)
    return HelperReader(adb, dump) if helper_available() else dump
