"""One app's own data: which runtime permissions it holds, and clearing it.

Clearing (`pm clear`) deletes the app's local data on the emulator, as a fresh install
would have it: its settings, its caches, what it saved, and the runtime permissions it was
granted. A walk clears the app under test between journeys so that what one journey
switched in it does not carry into the next; the permissions it held when the walk began
are granted again right after, and the ones it was denied stay denied.

Only ever the app under test: the caller (journey.pipeline) asks the guard first.
"""

import re

from journey.device.android.adb import AdbRunner
from journey.errors import DeviceError

PACKAGE = re.compile(r"[A-Za-z][\w]*(\.[A-Za-z][\w]*)+")
PERMISSION = re.compile(r"[A-Za-z][\w.]*")
# A permission the system or a policy holds for the app is not the app's to lose or get
# back: `pm clear` leaves it, and `pm grant` refuses it.
FIXED = ("SYSTEM_FIXED", "POLICY_FIXED")


def _check_package(package: str) -> None:
    if not PACKAGE.fullmatch(package):
        raise DeviceError(f"{package!r} is not a package name")


def parse_granted(dump: str) -> tuple[str, ...]:
    """The runtime permissions granted, from `dumpsys package <pkg>` (its first "runtime
    permissions:" list, the first user's), leaving out those the system or a policy holds."""
    granted: list[str] = []
    lines = dump.splitlines()
    start = next((i for i, line in enumerate(lines)
                  if line.strip() == "runtime permissions:"), None)
    if start is None:
        return ()
    indent = len(lines[start]) - len(lines[start].lstrip())
    for line in lines[start + 1:]:
        if not line.strip():
            continue
        if len(line) - len(line.lstrip()) <= indent:
            break                                # the list is over
        m = re.match(r"\s*([\w.]+): granted=true\b(.*)", line)
        if m and not any(flag in m.group(2) for flag in FIXED):
            granted.append(m.group(1))
    return tuple(dict.fromkeys(granted))


def granted_permissions(adb: AdbRunner, package: str) -> tuple[str, ...]:
    """The runtime permissions `package` holds now."""
    _check_package(package)
    return parse_granted(adb.text("shell", "dumpsys", "package", package, timeout=30))


def clear(adb: AdbRunner, package: str, grant: tuple[str, ...] = ()) -> None:
    """Delete `package`'s own data (`pm clear`), then grant it `grant` again. Raises
    DeviceError when either does not take: the app is then not as the walk began."""
    _check_package(package)
    out = adb.text("shell", "pm", "clear", package, timeout=60)
    if "Success" not in out:
        raise DeviceError(f"the data of {package} could not be cleared: {out.strip()[:120]}")
    failed = []
    for permission in grant:
        if not PERMISSION.fullmatch(permission):
            raise DeviceError(f"{permission!r} is not a permission name")
        try:
            adb.text("shell", "pm", "grant", package, permission, timeout=30)
        except DeviceError:
            failed.append(permission)
    if failed:
        raise DeviceError(f"{package} could not be granted again: {', '.join(failed)}")
