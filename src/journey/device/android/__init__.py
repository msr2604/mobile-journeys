"""The Android adapter: an emulator driven through adb, behind journey.device.Device.

Depends on: journey.device (the port and the conditions), journey.screen, journey.errors.
"""

from journey.device.android.adb import Adb, find_adb, pick_serial
from journey.device.android.device import AndroidDevice

__all__ = ["Adb", "AndroidDevice", "find_adb", "pick_serial"]
