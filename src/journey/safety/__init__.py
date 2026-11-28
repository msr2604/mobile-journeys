"""Safety: the guard every action passes through, and the rules it goes by.

Depends on: journey.screen only. The part most likely to be used on its own.
"""

from journey.safety.guard import Guard, Verdict

__all__ = ["Guard", "Verdict"]
