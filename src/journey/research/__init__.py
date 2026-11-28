"""Stage 1: user journeys from public information.

Depends on: the journey list (journey.book) and its home, journey.llm and
journey.stopping. Needs no phone and never reads the app's source.
"""

from journey.research.researcher import Researcher, ResearchResult

__all__ = ["ResearchResult", "Researcher"]
