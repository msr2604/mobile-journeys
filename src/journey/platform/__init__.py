"""Platform profiles: what differs from Android to iOS, so the rest of journey need not
say it.

- `PlatformProfile`: ids, system packages, dialogs, kinds of control, touch target, the
  back button, for one platform
- `ANDROID`, `IOS`: the two profiles; `profile_for("android")` picks one by name
- `Toolkit`: one UI toolkit's habits (Jetpack Compose, XML Views, SwiftUI, UIKit)

Depends on: journey.screen only.
"""

from journey.platform.android import ANDROID, COMPOSE, VIEWS
from journey.platform.ios import IOS, SWIFTUI, UIKIT
from journey.platform.profile import PlatformProfile, Toolkit

PROFILES = {p.name: p for p in (ANDROID, IOS)}


def profile_for(name: str) -> PlatformProfile:
    """The profile of the platform called `name` ("android", "ios")."""
    try:
        return PROFILES[name.lower()]
    except KeyError:
        raise ValueError(f"no platform profile for {name!r}: one of "
                         f"{', '.join(PROFILES)}") from None


__all__ = ["ANDROID", "COMPOSE", "IOS", "PROFILES", "SWIFTUI", "UIKIT", "VIEWS",
           "PlatformProfile", "Toolkit", "profile_for"]
