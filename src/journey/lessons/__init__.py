"""Lessons about journey itself: counted facts from a run, suggested changes, and a person's
decision on each. Nothing in this package changes journey's behaviour.

A lesson must hold for any app on any platform. A suggestion that would only make journey
better at the app that was tested is left out, and the record shows how many different
apps have raised each lesson.

Depends on: journey_core.book and journey_core.llm.
"""

from journey.lessons.lesson import Area, Decision, Lesson, LessonBook
from journey.lessons.reflect import Reflection, reflect
from journey.lessons.signals import Signal, collect

__all__ = ["Area", "Decision", "Lesson", "LessonBook", "Reflection", "Signal", "collect",
           "reflect"]
