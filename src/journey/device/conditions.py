"""Settings a person may have their phone on, which a walk can be made under.

Many people do not use a phone as it comes out of the box: the text is set larger, the
screen is dark. An app that works only on default settings does not work for them. A
`Condition` names one such setting by what it means, whatever the phone: the text scale,
the theme, one app's language.

A walk can also be made with the app in another language (`language("fr", package)`): only
that app's language is changed, never the phone's.

Each device adapter knows how to put its phone under a condition and back again (Android:
journey.device.android.settings). Nothing here names a platform's own setting.
"""

import re
from dataclasses import dataclass

from journey.errors import DeviceError


@dataclass(frozen=True, slots=True)
class Condition:
    key: str                     # "large_text"
    label: str                   # for people
    text_scale: float = 0.0      # 2.0 for text at twice its size; 0 leaves it alone
    theme: str = ""              # "dark" or "light"; "" leaves it alone
    language: str = ""           # a language tag: "fr", "ar", "pt-BR"
    package: str = ""            # the app whose language is set


LARGE_TEXT = Condition("large_text", "largest text (200%)", text_scale=2.0)
DARK = Condition("dark", "dark mode", theme="dark")
# Every walk names its theme: the phone is set to it, not left as it happens to be.
LIGHT_MODE = Condition("light", "light mode", theme="light")


LANGUAGE_TAG = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*")


def language(tag: str, package: str) -> Condition:
    """The app `package` shown in the language `tag` ("fr", "ar", "pt-BR")."""
    if not LANGUAGE_TAG.fullmatch(tag):
        raise DeviceError(f"{tag!r} is not a language tag; use one like fr, ar or pt-BR")
    return Condition(f"language-{tag}", f"the app in {tag}", language=tag, package=package)


def is_english(tag: str) -> bool:
    """"en", "en-US", "en_GB": yes. "fr", "", "eng-x": no."""
    return re.split(r"[-_]", tag.strip(), maxsplit=1)[0].lower() == "en"
