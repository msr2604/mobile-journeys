"""Settings in one place. Defaults are the product's choices; the environment may override."""

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

from journey_core.errors import ConfigError
from journey_core.llm import BACKENDS, backend_from

EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Where model calls go (BACKENDS): "plan" runs them through Claude Code on a signed-in
# Claude plan; "api" sends them to the Anthropic API, billed per call to the key's account
# (opt-in). The names, and how JOURNEY_BACKEND is read (`backend_from`), are
# journey_core's, so every tool of the family reads it the same way.
# How the app is put back between the journeys of a walk (journey.pipeline): its data
# cleared ("clear"), or the emulator snapshot loaded again ("snapshot"). Loading a snapshot
# many times in a row can crash some emulators' graphics, so clearing is the default.
RESETS = ("clear", "snapshot")
# What journey records about its own use (journey.telemetry, docs/TELEMETRY.md): "off"
# nothing at all; "local" (the default) a file in the workspace and nothing sent; "1"
# command counters and "2" run summaries too, sent only to an OpenTelemetry endpoint the
# person sets themselves (JOURNEY_OTEL_ENDPOINT). Without an endpoint, 1 and 2 send nothing.
TELEMETRY_LEVELS = ("off", "local", "1", "2")
# What marks a folder named "workspace" as journey's: its apps, or your own app list. A
# folder holding only telemetry/ is not one (any command used to make that, wherever it ran).
WORKSPACE_MARKS = ("apps", "apps.toml")


def find_home(start: Path | None = None) -> Path:
    """The workspace when JOURNEY_HOME is not set: the nearest `workspace` folder that is
    journey's, in the current folder or one above it (as git finds its repository), so
    `journey stop` or `journey serve` from a sub-folder uses the same one. With none, a new
    `workspace` in the current folder. Always an absolute path."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        candidate = folder / "workspace"
        if any((candidate / mark).exists() for mark in WORKSPACE_MARKS):
            return candidate
    return here / "workspace"


@dataclass(frozen=True, slots=True)
class Settings:
    home: Path = field(default_factory=find_home)
    backend: str = "plan"
    model: str = "claude-opus-5-5"
    effort: str = "high"             # research and list tidy-up: few calls, most judgement
    # The explorer's moves: hundreds of calls, most of them simple ("tap Search").
    explore_effort: str = "medium"
    # The modules' own model calls (journey build, journey use): one small call per step or
    # per screen. JOURNEY_ACCESS_EFFORT sets it.
    access_effort: str = "medium"
    # Both loops stop when this long passes with no new journey (see journey_core.stopping).
    quiet_seconds: float = 120.0
    research_parallel: int = 4
    # Safety valve, not a goal: one journey gets at most this many moves.
    max_moves_per_journey: int = 30
    # Free exploration (no journey left to walk) gets at most this many moves in a row.
    max_free_moves: int = 40
    # The model's copy of a screenshot: longest side in pixels (0 = full size). The saved
    # screenshot is always the original.
    model_image_side: int = 1200
    # Before each decision the explorer waits for the screen to stop changing, at most this
    # many seconds (0 = do not wait). See journey_walker.explore.settle.
    settle_seconds: float = 3.0
    # The emulator snapshot every walk starts from ("" = none): the same state each time,
    # so runs can be compared, and what a walk changes in the app is undone by the next.
    # An app's own `snapshot` in apps.toml, or --snapshot, goes before it.
    snapshot: str = ""
    # How the app is put back between journeys (RESETS). The snapshot is loaded once at the
    # start of a walk either way. --reset goes before it.
    reset: str = "clear"
    # TELEMETRY_LEVELS; JOURNEY_TELEMETRY sets it.
    telemetry: str = "local"
    # Where events go at level 1 or 2: the person's own OpenTelemetry collector or a
    # vendor's OTLP/HTTP address ("" = nowhere). journey has no address of its own.
    otel_endpoint: str = ""
    # Headers sent with them ("api-key=...,x-team=..."), e.g. a vendor's key. Never shown.
    otel_headers: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        for effort in (self.effort, self.explore_effort, self.access_effort):
            if effort not in EFFORTS:
                raise ConfigError(f"effort must be one of {EFFORTS}, not {effort!r}")
        if self.backend not in BACKENDS:
            raise ConfigError(f"JOURNEY_BACKEND must be one of {BACKENDS}, not "
                              f"{self.backend!r}")
        if self.reset not in RESETS:
            raise ConfigError(f"JOURNEY_RESET must be one of {RESETS}, not {self.reset!r}")
        if self.telemetry not in TELEMETRY_LEVELS:
            raise ConfigError(f"JOURNEY_TELEMETRY must be one of {TELEMETRY_LEVELS}, not "
                              f"{self.telemetry!r}")
        if self.otel_endpoint and not self.otel_endpoint.startswith(("http://", "https://")):
            raise ConfigError("JOURNEY_OTEL_ENDPOINT must start with http:// or https://")
        for name, value in (("JOURNEY_QUIET_SECONDS", self.quiet_seconds),
                            ("JOURNEY_SETTLE_SECONDS", self.settle_seconds)):
            if not math.isfinite(value):
                raise ConfigError(f"{name} must be a number of seconds, not {value!r}")
        if self.quiet_seconds <= 0 or self.settle_seconds < 0:
            raise ConfigError("JOURNEY_QUIET_SECONDS must be more than 0 and "
                              "JOURNEY_SETTLE_SECONDS 0 or more")
        if self.research_parallel < 1 or self.max_moves_per_journey < 1:
            raise ConfigError("JOURNEY_RESEARCH_PARALLEL and JOURNEY_MAX_MOVES must be 1 or more")
        if self.max_free_moves < 0 or self.model_image_side < 0:
            raise ConfigError("JOURNEY_MAX_FREE_MOVES and JOURNEY_IMAGE_SIDE must be 0 or more")


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """Settings from JOURNEY_* environment variables on top of the defaults."""
    e = os.environ if env is None else env
    base = Settings(home=Path())             # the defaults; home is found below
    try:
        return Settings(
            home=Path(e["JOURNEY_HOME"]).expanduser().absolute() if e.get("JOURNEY_HOME")
            else find_home(),
            backend=backend_from(env=e),     # "API" is "api"; empty is the default
            model=e.get("JOURNEY_MODEL", base.model),
            effort=e.get("JOURNEY_EFFORT", base.effort),
            explore_effort=e.get("JOURNEY_EXPLORE_EFFORT", base.explore_effort),
            access_effort=e.get("JOURNEY_ACCESS_EFFORT", base.access_effort),
            quiet_seconds=float(e.get("JOURNEY_QUIET_SECONDS", base.quiet_seconds)),
            research_parallel=int(e.get("JOURNEY_RESEARCH_PARALLEL", base.research_parallel)),
            max_moves_per_journey=int(e.get("JOURNEY_MAX_MOVES", base.max_moves_per_journey)),
            max_free_moves=int(e.get("JOURNEY_MAX_FREE_MOVES", base.max_free_moves)),
            model_image_side=int(e.get("JOURNEY_IMAGE_SIDE", base.model_image_side)),
            settle_seconds=float(e.get("JOURNEY_SETTLE_SECONDS", base.settle_seconds)),
            snapshot=e.get("JOURNEY_SNAPSHOT", base.snapshot),
            reset=e.get("JOURNEY_RESET", base.reset),
            telemetry=e.get("JOURNEY_TELEMETRY", base.telemetry).strip().lower(),
            otel_endpoint=e.get("JOURNEY_OTEL_ENDPOINT", base.otel_endpoint).strip(),
            otel_headers=e.get("JOURNEY_OTEL_HEADERS", base.otel_headers),
        )
    except ValueError as err:
        raise ConfigError(f"bad JOURNEY_* setting: {err}") from err
