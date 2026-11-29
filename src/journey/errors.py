"""One error tree, so callers can tell "your setup" from "the model" from "the device"."""


class JourneyError(Exception):
    """Base class: anything journey raises on purpose."""


class ConfigError(JourneyError):
    """The setup is wrong or incomplete (unknown app, missing tool, bad setting)."""


class LLMError(JourneyError):
    """A model call failed or its answer could not be used."""


class PlanLimitError(LLMError):
    """The Claude plan's usage limit was reached; nothing more can be asked for now."""


class DeviceError(JourneyError):
    """The device did not do what was asked (adb failed, no screen, frozen emulator)."""


class NotRestoredError(DeviceError):
    """A setting that was switched for a moment could not be put back, so the phone is
    not as a walk needs it. Nothing more is pressed: the walk ends."""

