"""Coverage: what the explorer reached, measured against the source map; and which walked
journeys a change to the code can touch.

Depends on: mobile-screen-graph (its data model and how words are compared) and journey_core.screen
(to read a saved screen). Never used by the explorer.
"""

from journey.coverage.affected import Affected, affected, screens_by_journey
from journey.coverage.measure import Coverage, Seen, measure, measure_walks, seen_from_steps
from journey.coverage.text import WordReader, screen_words, seen_by_text

__all__ = ["Affected", "Coverage", "Seen", "WordReader", "affected", "measure", "measure_walks",
           "screen_words", "screens_by_journey", "seen_by_text", "seen_from_steps"]
