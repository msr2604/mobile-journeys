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


class Blocked(JourneyError):
    """The safety guard refused an action. The agent picks another one."""
