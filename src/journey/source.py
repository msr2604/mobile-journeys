"""Stage 2: the app's screens and paths, counted from its source code (measurement only).

The counting is done by the mobile-screen-graph package
(https://github.com/msr2604/mobile-screen-graph), which needs no phone and no model. This
module is the only door to it: the rest of journey imports its types from here. It hands
it journey's catalog entry and turns its errors into journey's own, so a bad setup reads
like every other one.

Takes in: an app from the catalog, a platform, and a folder or repository with its source.
Gives back: a source map (`SourceMap`): every screen and path, the start screen, and
whether each is in scope.
Depends on: journey.catalog, journey_core.errors, and the mobile-screen-graph package.
"""

from collections.abc import Callable
from functools import wraps
from pathlib import Path

import mobile_screen_graph as _graph
from journey_core.catalog import App, Platform
from journey_core.errors import ConfigError
from mobile_screen_graph import (
    Scope,
    SetupError,
    SourceMap,
    SourcePath,
    SourceScreen,
    checkout,
)
from mobile_screen_graph.checkout import clone_url, mask
from mobile_screen_graph.words import as_drawn


def _as_config_error[**P, R](call: Callable[P, R]) -> Callable[P, R]:
    @wraps(call)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return call(*args, **kwargs)
        except SetupError as err:
            raise ConfigError(str(err)) from err
    return wrapped


@_as_config_error
def analyze(app: App, platform: Platform, root: Path, commit: str = "") -> SourceMap:
    """Count `root` (the app's source for `platform`) into a classified source map."""
    return _graph.analyze(app, platform, root, commit)


ensure_checkout = _as_config_error(_graph.ensure_checkout)
changed_files = _as_config_error(_graph.changed_files)
commit_of = _as_config_error(_graph.commit_of)
local_folder = _as_config_error(_graph.local_folder)

__all__ = ["Scope", "SourceMap", "SourcePath", "SourceScreen", "analyze", "as_drawn",
           "changed_files", "checkout", "clone_url", "commit_of", "ensure_checkout",
           "local_folder", "mask"]
