"""What journey records about its own use, and (only when the person asks) where it sends it.

    record(workspace, consent, event, version)   keep one event; send it if allowed
    preview(history, level, version, last)       exactly what would be sent, as OTLP JSON

docs/TELEMETRY.md says in plain words what is recorded at each level.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from journey_core.workspace import Workspace

from journey.telemetry import local, otel, redact
from journey.telemetry.otel import Post
from journey.telemetry.schema import (
    SCHEMA,
    Benchmark,
    Command,
    Error,
    Event,
    ReaderGap,
    RunSummary,
    Score,
    envelope,
    fields_of,
)

log = logging.getLogger(__name__)
OFF, LOCAL = "off", "local"
SENDING = {"1": 1, "2": 2}

__all__ = ["SCHEMA", "Benchmark", "Command", "Consent", "Error", "Event", "ReaderGap",
           "RunSummary", "Score", "build", "local", "otel", "preview", "record", "redact"]


@dataclass(frozen=True, slots=True)
class Consent:
    """What the person chose (config.TELEMETRY_LEVELS) and where they want events sent."""

    level: str = LOCAL
    endpoint: str = ""
    headers: str = field(default="", repr=False)

    @property
    def records(self) -> bool:
        return self.level != OFF

    @property
    def sends(self) -> bool:
        """Only at level 1 or 2 and with an endpoint the person set: never by default."""
        return self.level in SENDING and bool(self.endpoint)

    @property
    def number(self) -> int:
        return SENDING.get(self.level, 0)


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(event: Event, install: str, version: str, at: str = "") -> dict[str, Any]:
    """An event in its envelope, its body built by the redaction allowlist."""
    kind = type(event).KIND
    return envelope(kind, redact.body(kind, fields_of(event)), install, version, at or now())


def record(workspace: Workspace, consent: Consent, event: Event, version: str,
           post: Post | None = None) -> dict[str, Any] | None:
    """Keep `event` in the workspace and, when the person allowed it, send it. Returns
    what was kept (None when telemetry is off or it could not be kept). Never raises:
    journey's bookkeeping must not fail a command that worked."""
    if not consent.records:
        return None
    try:
        kept = build(event, local.install_id(workspace), version)
        local.append(workspace, kept)
    except Exception as err:              # a workspace that cannot be written: say nothing
        log.debug("telemetry: not kept: %s", type(err).__name__)
        return None
    if consent.sends:
        try:
            # the counters are totals over the whole local record, so it is read back
            otel.send(consent.endpoint, consent.headers,
                      otel.payloads(local.read(workspace), consent.number, version, last=1),
                      post)
        except Exception as err:          # a damaged record: the event stays kept
            log.debug("telemetry: not sent: %s", type(err).__name__)
    return kept


def preview(history: list[dict[str, Any]], level: int, version: str, last: int = 0
            ) -> list[tuple[str, dict[str, Any]]]:
    """What sending the last `last` events of the local record `history` (all when 0) at
    `level` would post, built by the very function the sender uses."""
    return otel.payloads(history, level, version, last)
