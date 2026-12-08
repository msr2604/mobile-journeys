"""Settings read from the environment."""

import pytest
from journey_core.errors import ConfigError

from journey.config import load_settings


def test_the_api_is_used_only_when_asked_for() -> None:
    assert load_settings({}).backend == "plan"
    assert load_settings({"JOURNEY_BACKEND": "api"}).backend == "api"
    with pytest.raises(ConfigError):
        load_settings({"JOURNEY_BACKEND": "something"})
