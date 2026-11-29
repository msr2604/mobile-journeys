"""Settings a person may have their phone on, which a walk can be made under.

Many people do not use a phone as it comes out of the box: the text is set larger, the
screen is dark. An app that works only on default settings does not work for them. A
`Condition` names one such setting; `applied` turns it on for the length of a walk and
always puts the phone back as it was, even if the walk fails.

A walk can also be made with the app in another language (`language("fr", package)`): only
that app's language is changed, never the phone's.

The conditions are described by what they mean, and each device adapter knows how to set
them (Android: `settings put`, `cmd uimode`, `cmd locale`).
"""

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from typing import Protocol

from journey.errors import DeviceError, NotRestoredError


@dataclass(frozen=True, slots=True)
class Condition:
    key: str                                             # "large_text"
    label: str                                           # for people
    settings: tuple[tuple[str, str, str], ...] = ()      # (namespace, key, value)
    night: str = ""                                      # "yes" for dark mode
    language: str = ""                                   # a language tag: "fr", "ar", "pt-BR"
    package: str = ""                                    # the app whose language is set


LARGE_TEXT = Condition("large_text", "largest text (200%)",
                       settings=(("system", "font_scale", "2.0"),))
DARK = Condition("dark", "dark mode", night="yes")
# Every walk names its theme: the phone is set to it, not left as it happens to be.
LIGHT_MODE = Condition("light", "light mode", night="no")


LANGUAGE_TAG = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*")


def language(tag: str, package: str) -> Condition:
    """The app `package` shown in the language `tag` ("fr", "ar", "pt-BR")."""
    if not LANGUAGE_TAG.fullmatch(tag):
        raise DeviceError(f"{tag!r} is not a language tag; use one like fr, ar or pt-BR")
    return Condition(f"language-{tag}", f"the app in {tag}", language=tag, package=package)


class Adjustable(Protocol):
    def get_setting(self, namespace: str, key: str) -> str: ...
    def put_setting(self, namespace: str, key: str, value: str) -> None: ...
    def night_mode(self) -> str: ...
    def set_night_mode(self, value: str) -> None: ...
    def app_language(self, package: str) -> str | None: ...
    def set_app_language(self, package: str, tags: str) -> None: ...


@contextmanager
def applied(device: Adjustable, condition: Condition) -> Iterator[None]:
    """Turn `condition` on, and put every changed setting back afterwards, whatever
    happens in between."""
    before = [(ns, key, device.get_setting(ns, key)) for ns, key, _ in condition.settings]
    night_before = device.night_mode() if condition.night else ""
    if condition.night and not night_before:
        # what cannot be read cannot be put back: do not change it
        raise DeviceError("could not read whether dark mode is on, so it was not changed")
    language_before = device.app_language(condition.package) if condition.language else ""
    if condition.language and language_before is None:
        raise DeviceError("this phone cannot set one app's language (it needs Android 13 "
                          "or later), so it was not changed")
    try:
        for ns, key, value in condition.settings:
            device.put_setting(ns, key, value)
        if condition.night:
            device.set_night_mode(condition.night)
        if condition.language:
            device.set_app_language(condition.package, condition.language)
        yield
    finally:
        failed: list[str] = []
        for ns, key, value in before:            # each on its own: one failure must not
            err = _put_back(partial(device.put_setting, ns, key, value))  # leave the others
            if err:
                failed.append(f"{ns} {key} back to {value or 'not set'} ({err})")
        if condition.night:
            err = _put_back(partial(device.set_night_mode, night_before))
            if err:
                failed.append(f"dark mode back to {night_before} ({err})")
        if condition.language:
            err = _put_back(partial(device.set_app_language, condition.package,
                                    language_before or ""))
            if err:
                was = language_before or "following the phone"
                failed.append(f"the language of {condition.package} back to {was} ({err})")
        if failed:
            raise NotRestoredError("the phone could not be put back as it was; set by "
                                   "hand: " + "; ".join(failed))


RESTORE_TRIES = 3


def _put_back(restore: Callable[[], None]) -> str:
    """Put one setting back, trying again when the phone does not answer. "" when it
    worked, else what went wrong the last time. Any error counts, not only the phone's
    own: whatever happens, the next setting is still put back."""
    said = ""
    for _ in range(RESTORE_TRIES):
        try:
            restore()
            return ""
        except Exception as err:
            said = str(err) or type(err).__name__
    return said
