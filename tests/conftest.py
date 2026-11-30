"""Shared by every test: no test records journey's own use, or sends it anywhere, unless
it turns telemetry on itself (tests/test_telemetry.py)."""

import pytest


@pytest.fixture(autouse=True)
def _no_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOURNEY_TELEMETRY", "off")
    for name in ("JOURNEY_OTEL_ENDPOINT", "JOURNEY_OTEL_HEADERS"):
        monkeypatch.delenv(name, raising=False)
