"""Words: are the app's own words plain enough to follow?

- `texts_of(elements)`: the distinct texts a screen shows (code)
- `measure(texts)`: sentence length, long words and a rough reading grade (code)
- `review(llm, screens)`: the above, plus a model judging the app's own words (not content
  written by others) for jargon, buttons that do not say what happens, errors with no way
  out, the same thing under two names, and unexplained abbreviations

Input is text: the words of one screen or of a journey's screens. No phone, no picture.

Depends on: journey.screen and journey.llm (the model interface) only.
"""

from journey.words.review import Reading, Seen, WordsReview, measure, review, texts_of

__all__ = ["Reading", "Seen", "WordsReview", "measure", "review", "texts_of"]
