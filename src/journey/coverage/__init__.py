"""Coverage: what the explorer reached, measured against the source map.

Depends on: journey.source (its data model and how words are compared) and journey.screen
(to read a saved screen). Never used by the explorer.
"""

from journey.coverage.measure import Coverage, Seen, measure, measure_walks, seen_from_steps
from journey.coverage.text import WordReader, screen_words, seen_by_text

__all__ = ["Coverage", "Seen", "WordReader", "measure", "measure_walks", "screen_words",
           "seen_by_text", "seen_from_steps"]
