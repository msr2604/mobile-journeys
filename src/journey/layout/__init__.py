"""Layout: does a screen still work with the text at its largest size?

Two things, each usable on its own:

- `fit(screen)`: text or controls past the edge of the screen, texts running into each
  other, from the screen's elements (code)
- `review(llm, png, screen)`: the above, plus a model looking at the large-text
  screenshot for text cut short, clipped or overlapping, controls out of reach, and text
  that did not grow

Input is one screenshot taken with large text (with the screen's elements when there are
any), never a phone: something else sets the phone's text size and takes the picture.

- `LAYOUT`: all of it as a module (journey.module), for a walked journey or one
  screenshot

Depends on: journey.screen, journey.llm (the model interface) and journey.module only.
"""

from journey.layout.fit import Problem, fit
from journey.layout.module import LAYOUT
from journey.layout.review import LayoutReview, Seen, review

__all__ = ["LAYOUT", "LayoutReview", "Problem", "Seen", "fit", "review"]
