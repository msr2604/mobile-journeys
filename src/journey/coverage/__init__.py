"""Coverage: what the explorer reached, measured against the source map.

Depends on: journey.source (its data model) only. Never used by the explorer.
"""

from journey.coverage.measure import Coverage, Seen, measure, seen_from_steps
from journey.coverage.text import screen_words, seen_by_text

__all__ = ["Coverage", "Seen", "measure", "screen_words", "seen_by_text", "seen_from_steps"]
