"""The phone: the interface a walk needs (`Device`) and the settings it can be made under.

The adapters live beside it, one folder a platform: `android/` (adb), `ios/` (none yet).
Only the composition root (journey.pipeline) picks one.

Depends on: journey.screen and journey.errors.
"""

from journey.device.port import Device
from journey.screen import Element, Observation

__all__ = ["Device", "Element", "Observation"]
