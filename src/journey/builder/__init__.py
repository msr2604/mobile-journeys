"""The builder: run the modules a person picked, on the journeys they picked.

Every module judges the same kind of input (a11y_lens.module): one journey as it was
walked. The builder's whole job is to put that input together and hand it over:

1. Work out what the picked modules need (`plan.py`). Most judge the light walk. Some
   judge the journey seen another way (with the largest text, in dark mode, in another
   language, or what moved): pictures kept of each screen by one second pass along the
   light walk's route. One needs a walk of its own (by ear). Either is made after the
   light walk of the same journey and is handed it; the second pass follows its moves.
2. Find each walk's saved material (`saved.py`, `steps.py`). A walk saves, for every
   move, the screenshot, the screen's elements and the control that was used, so a walk
   is made once and judged as often as wanted. A walk that is missing is made by the
   `Walker` the builder is given (journey.pipeline provides one that drives the phone);
   without one, the modules that need it answer "not checked".
3. Hand each picked module its walk and file its result, under the pick's name
   (`judging.py`, `results.py`).

It knows no module: it is handed picks, calls `judge`, and stores what comes back. Only
the picked modules run, and running one again replaces that one result and keeps the rest.

Everything is kept in one file per app, `results.json` (`results.py`), with the scorecard
worked out from it (`findings.py`). Walks made for modules live under `walks/<walk>/`,
each on a scratch copy of the journey list, so the real list, its statuses and its runs
are never touched.

Depends on: the kernel (journey_core.book, journey_core.errors, journey_core.workspace),
journey_walker.explore (to read what a walk saved), journey_core.imaging, a11y_lens.module,
journey_core.platform, journey.scorecard, journey.wcag21 and journey_core.screen.
"""

from journey.builder.findings import Rules, scorecard
from journey.builder.judging import (
                                     Walker,
                                     Watch,
                                     build,
                                     journeys_of,
                                     judge_shot,
                                     load_screen,
                                     up_to_date,
)
from journey.builder.plan import Picked
from journey.builder.problems import pictures, problems
from journey.builder.results import (
                                     build_of_run,
                                     builds_line,
                                     counting,
                                     mark_judged_on,
                                     out_of_date_line,
                                     read_results,
)
from journey.builder.saved import CAPTURED, material, save_walk
from journey.builder.steps import Material

__all__ = ["CAPTURED", "Material", "Picked", "Rules", "Walker", "Watch", "build",
           "build_of_run", "builds_line", "counting", "journeys_of", "judge_shot",
           "load_screen", "mark_judged_on", "material", "out_of_date_line", "pictures",
           "problems", "read_results",
           "save_walk", "scorecard", "up_to_date"]
