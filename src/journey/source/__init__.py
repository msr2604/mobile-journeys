"""Stage 2: screens and paths counted from the app's source code (measurement only).

One reader a UI toolkit (android/, ios/, flutter/, react_native/), picked by the app's
framework. Depends on: journey.catalog, journey.errors. Needs no phone and no model.
"""

from journey.source.analyzer import analyze
from journey.source.checkout import commit_of, ensure_checkout, mask
from journey.source.model import Scope, SourceMap, SourcePath, SourceScreen

__all__ = ["Scope", "SourceMap", "SourcePath", "SourceScreen", "analyze", "commit_of",
           "ensure_checkout", "mask"]
