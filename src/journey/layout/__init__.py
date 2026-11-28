"""Layout: does a screen still work with the text at its largest size?

Two things, each usable on its own:

- `fit(screen)`: text or controls past the edge of the screen, texts running into each
  other, from the screen's elements (code)
- `review(llm, png, screen)`: the above, plus a model looking at the large-text
  screenshot for text cut short, clipped or overlapping, controls out of reach, and text
  that did not grow

Input is one screenshot taken with large text (with the screen's elements when there are
any), never a phone: something else sets the phone's text size and takes the picture.

Depends on: journey.screen and journey.llm (the model interface) only.
"""

from journey.layout.fit import Problem, fit
from journey.layout.review import LayoutReview, Seen, review

__all__ = ["LayoutReview", "Problem", "Seen", "fit", "review"]
