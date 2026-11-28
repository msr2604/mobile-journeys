"""Stage 3: an AI agent walks the journeys in the real app and records what it saw.

Depends on: the journey list (journey.book), journey.device, journey.llm,
journey.safety, journey.screen and journey.stopping. Never sees the source map.
"""

from journey.explore.agent import Explorer, ExploreResult
from journey.explore.recorder import Recorder, RunRecord, read_steps
from journey.explore.verifier import Verdict, Verifier

__all__ = ["ExploreResult", "Explorer", "Recorder", "RunRecord", "Verdict", "Verifier",
           "read_steps"]
