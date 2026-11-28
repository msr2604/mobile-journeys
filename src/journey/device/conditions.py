"""Settings a person may have their phone on, which a walk can be made under.

Many people do not use a phone as it comes out of the box: the text is set larger, the
screen is dark, text is drawn with extra contrast. An app that works only on default
settings does not work for them. A `Condition` names one such setting; `applied` turns it
on for the length of a walk and always puts the phone back as it was, even if the walk
fails.

The conditions are described by what they mean, and each device adapter knows how to set
them (Android: `settings put` and `cmd uimode`).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol

from journey.errors import DeviceError


@dataclass(frozen=True, slots=True)
class Condition:
    key: str                                             # "large_text"
    label: str                                           # for people
    settings: tuple[tuple[str, str, str], ...] = ()      # (namespace, key, value)
    night: str = ""                                      # "yes" for dark mode


LARGE_TEXT = Condition("large_text", "largest text (200%)",
                       settings=(("system", "font_scale", "2.0"),))
DARK = Condition("dark", "dark mode", night="yes")
HIGH_CONTRAST = Condition("high_contrast", "high-contrast text",
                          settings=(("secure", "high_text_contrast_enabled", "1"),))


class Adjustable(Protocol):
    def get_setting(self, namespace: str, key: str) -> str: ...
    def put_setting(self, namespace: str, key: str, value: str) -> None: ...
    def night_mode(self) -> str: ...
    def set_night_mode(self, value: str) -> None: ...


@contextmanager
def applied(device: Adjustable, condition: Condition) -> Iterator[None]:
    """Turn `condition` on, and put every changed setting back afterwards, whatever
    happens in between."""
    before = [(ns, key, device.get_setting(ns, key)) for ns, key, _ in condition.settings]
    night_before = device.night_mode() if condition.night else ""
    if condition.night and not night_before:
        # what cannot be read cannot be put back: do not change it
        raise DeviceError("could not read whether dark mode is on, so it was not changed")
    try:
        for ns, key, value in condition.settings:
            device.put_setting(ns, key, value)
        if condition.night:
            device.set_night_mode(condition.night)
        yield
    finally:
        failed: list[str] = []
        for ns, key, value in before:            # each on its own: one failure must not
            try:                                 # leave the others changed
                device.put_setting(ns, key, value)
            except DeviceError as err:
                failed.append(f"{ns} {key} back to {value or 'not set'} ({err})")
        if condition.night:
            try:
                device.set_night_mode(night_before)
            except DeviceError as err:
                failed.append(f"dark mode back to {night_before} ({err})")
        if failed:
            raise DeviceError("the phone could not be put back as it was; set by hand: "
                              + "; ".join(failed))
