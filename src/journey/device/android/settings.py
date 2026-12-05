"""How Android is put under a condition (journey.device.conditions), and put back.

A condition says what it means ("the largest text", "dark mode", "the app in French"). This
file says how Android does it:

- text size: `settings put system font_scale`
- dark or light: `cmd uimode night yes|no`
- one app's language: `cmd locale set-app-locales` (Android 13 and later)

`applied` turns a condition on for the length of a walk and always puts every changed
setting back, even if the walk fails. `not_english` says, before a walk starts, whether the
phone or the app is set to a language other than English, and how to set it back.
"""

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from typing import Protocol

from journey.device.android.adb import AdbRunner
from journey.device.conditions import Condition, is_english
from journey.errors import DeviceError, NotRestoredError

THEMES = {"dark": "yes", "light": "no"}      # a theme, as `cmd uimode night` names it


@dataclass(frozen=True, slots=True)
class AndroidChanges:
    """A condition in Android's own words: the settings, the night mode, the language."""

    key: str
    label: str
    settings: tuple[tuple[str, str, str], ...] = ()      # (namespace, key, value)
    night: str = ""                                      # "yes" for dark mode
    language: str = ""                                   # a language tag: "fr", "ar", "pt-BR"
    package: str = ""                                    # the app whose language is set


def for_android(condition: Condition) -> AndroidChanges:
    """What Android changes to put the phone under `condition`."""
    settings = (("system", "font_scale", str(condition.text_scale)),) \
        if condition.text_scale else ()
    return AndroidChanges(condition.key, condition.label, settings=settings,
                          night=THEMES.get(condition.theme, ""),
                          language=condition.language, package=condition.package)


# ---- the commands, for one phone ------------------------------------------------------
def get_setting(adb: AdbRunner, namespace: str, key: str) -> str:
    """A system setting's value; "" when it is not set."""
    value = adb.text("shell", "settings", "get", namespace, key).strip()
    return "" if value == "null" else value


def put_setting(adb: AdbRunner, namespace: str, key: str, value: str) -> None:
    """Set a system setting; "" puts it back to "not set"."""
    if value == "":
        adb.text("shell", "settings", "delete", namespace, key)
        if get_setting(adb, namespace, key):             # some settings cannot be deleted
            raise DeviceError(f"{namespace} {key} could not be unset")
    else:
        adb.text("shell", "settings", "put", namespace, key, value)


def night_mode(adb: AdbRunner) -> str:
    """Dark mode: "yes", "no" or "auto"."""
    out = adb.text("shell", "cmd", "uimode", "night")
    m = re.search(r"Night mode:\s*(\w+)", out)
    return m.group(1).lower() if m else ""


def set_night_mode(adb: AdbRunner, value: str) -> None:
    adb.text("shell", "cmd", "uimode", "night", value)


def phone_language(adb: AdbRunner) -> str:
    """The phone's own language ("en-US"): the first of the languages it is set to, else
    the one it was built with. "" when none can be read."""
    listed = get_setting(adb, "system", "system_locales")
    if listed.split(",")[0].strip():
        return listed.split(",")[0].strip()
    for prop in ("persist.sys.locale", "ro.product.locale"):
        value = adb.text("shell", "getprop", prop).strip()
        if value:
            return value
    return ""


def app_language(adb: AdbRunner, package: str) -> str | None:
    """The languages one app is set to show ("fr", "fr,en"; "" when it follows the
    phone). None when the phone cannot say (Android before 13)."""
    try:
        out = adb.text("shell", "cmd", "locale", "get-app-locales", package)
    except DeviceError:
        return None
    m = re.search(r"are \[(.*)\]", out)
    return m.group(1).strip() if m else None


def set_app_language(adb: AdbRunner, package: str, tags: str) -> None:
    """Set one app's language by its tag ("fr", "ar"); "" makes it follow the phone
    again. Only that app changes; the phone's own language is left alone."""
    args = ["shell", "cmd", "locale", "set-app-locales", package]
    adb.text(*args, *(["--locales", tags] if tags else []))


# ---- walks are made in English --------------------------------------------------------
class Spoken(Protocol):
    serial: str
    def phone_language(self) -> str: ...
    def app_language(self, package: str) -> str | None: ...


def not_english(device: Spoken, package: str) -> str:
    """What to change before a walk, when the phone or the app `package` is not set to
    English; "" when both are. The guard goes by English words, so a walk is never made in
    another language (docs/SAFETY.md). The app's own language counts first: it is what the
    app shows. Nothing is changed here; the person decides."""
    own = device.app_language(package) or ""        # "" (or None): it follows the phone
    first = own.split(",")[0].strip()
    if first and not is_english(first):
        return (f"{package} is set to its own language ({own}), and walks are made in "
                "English, the language the safety guard reads. Set it back to follow the "
                f"phone (Settings > Apps > {package} > Language, or `adb -s {device.serial} "
                f"shell cmd locale set-app-locales {package}`), then try again")
    phone = device.phone_language()
    if not phone:
        return (f"could not read the language of {device.serial}, and walks are made in "
                "English, the language the safety guard reads. Check that it is set to "
                "English (Settings > System > Languages), then try again")
    if not is_english(phone):
        return (f"{device.serial} is set to {phone}, and walks are made in English, the "
                "language the safety guard reads. Set the phone to English (Settings > "
                "System > Languages), or name a snapshot saved in English, then try again")
    return ""


# ---- a condition for the length of a walk ---------------------------------------------
class Adjustable(Protocol):
    def get_setting(self, namespace: str, key: str) -> str: ...
    def put_setting(self, namespace: str, key: str, value: str) -> None: ...
    def night_mode(self) -> str: ...
    def set_night_mode(self, value: str) -> None: ...
    def app_language(self, package: str) -> str | None: ...
    def set_app_language(self, package: str, tags: str) -> None: ...


@contextmanager
def applied(device: Adjustable, condition: Condition | AndroidChanges) -> Iterator[None]:
    """Turn `condition` on, and put every changed setting back afterwards, whatever
    happens in between."""
    changes = condition if isinstance(condition, AndroidChanges) else for_android(condition)
    before = [(ns, key, device.get_setting(ns, key)) for ns, key, _ in changes.settings]
    night_before = device.night_mode() if changes.night else ""
    if changes.night and not night_before:
        # what cannot be read cannot be put back: do not change it
        raise DeviceError("could not read whether dark mode is on, so it was not changed")
    language_before = device.app_language(changes.package) if changes.language else ""
    if changes.language and language_before is None:
        raise DeviceError("this phone cannot set one app's language (it needs Android 13 "
                          "or later), so it was not changed")
    try:
        for ns, key, value in changes.settings:
            device.put_setting(ns, key, value)
        if changes.night:
            device.set_night_mode(changes.night)
        if changes.language:
            device.set_app_language(changes.package, changes.language)
        yield
    finally:
        _restore(device, changes, before, night_before, language_before)


def _restore(device: Adjustable, changes: AndroidChanges,
             before: list[tuple[str, str, str]], night_before: str,
             language_before: str | None) -> None:
    """Put back what `applied` changed, each on its own: one failure must not leave the
    others. Raises NotRestoredError naming what is left to set by hand. A Ctrl-C (or a
    `kill`) that arrives meanwhile is held until every setting was tried, then raised."""
    failed: list[str] = []
    held: list[BaseException] = []
    for ns, key, value in before:
        err = _put_back(partial(device.put_setting, ns, key, value), held)
        if err:
            failed.append(f"{ns} {key} back to {value or 'not set'} ({err})")
    if changes.night:
        err = _put_back(partial(device.set_night_mode, night_before), held)
        if err:
            failed.append(f"dark mode back to {night_before} ({err})")
    if changes.language:
        err = _put_back(partial(device.set_app_language, changes.package,
                                language_before or ""), held)
        if err:
            was = language_before or "following the phone"
            failed.append(f"the language of {changes.package} back to {was} ({err})")
    if failed:
        raise NotRestoredError("the phone could not be put back as it was; set by "
                               "hand: " + "; ".join(failed))
    if held:
        raise held[0]


RESTORE_TRIES = 3


def _put_back(restore: Callable[[], None], held: list[BaseException]) -> str:
    """Put one setting back, trying again when the phone does not answer. "" when it
    worked, else what went wrong the last time. Any error counts, not only the phone's
    own: whatever happens, the next setting is still put back. That holds for a second
    Ctrl-C too: it is kept in `held` for the caller to raise at the end, and the setting
    is tried again."""
    said = ""
    for _ in range(RESTORE_TRIES):
        try:
            restore()
            return ""
        except Exception as err:
            said = str(err) or type(err).__name__
        except BaseException as err:             # Ctrl-C, a kill: not now
            held.append(err)
            said = "interrupted"
    return said
