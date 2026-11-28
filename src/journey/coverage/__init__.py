"""Coverage: what the explorer reached, measured against the source map.

Depends on: journey.source (its data model) only. Never used by the explorer.
"""

from journey.coverage.measure import Coverage, Seen, measure, seen_from_steps

__all__ = ["Coverage", "Seen", "measure", "seen_from_steps"]
