"""What a walk does to the app after each reset, as recipes.

An app whose data was cleared between journeys shows its onboarding again (its welcome
pages, a region to pick, a prompt to sign up that is declined). The first time in a walk
the model takes it through them under the guard, as for any first launch (no sign-in,
optional prompts declined), and the moves it made are kept as a recipe. The next times
the recipe is followed (journey.explore.replay): each move only on the screen it was made
on, each one checked by the guard like any other. Where the screen differs, the model
decides, and the onboarding it then finishes becomes the recipe.

A screen that shows only some of the times (a "What's new" dialog, a tip) is an optional
step: when it does not show, its move is skipped and the recipe goes on. When the model
had to step in, the moves of the old recipe whose screens did not show this time are kept
in the new one, so a dialog that comes and goes does not make each recipe forget it.

The same is kept for putting the app back as it was at the start of the walk
(`start_state.py`): a map that was full and is empty after a clear, brought back by a
"my location" press. The moves the model made for that are a second recipe, followed
after the next resets.

A recipe ends where the model said the app was ready. A recipe followed to that screen
says the app is ready by itself; a recipe that met another screen hands the end back to
the model. What was done counts only once the walk says it worked (`settle`): for the
first-launch screens, that the app got ready; for putting it back, that the screen is as
it was.
"""

from typing import Any

from journey.explore.replay import Recorded, Replayer, Script
from journey.explore.turn import JourneyState, Turn
from journey.platform import PlatformProfile
from journey.screen import Observation

ONBOARDING = "(onboarding)"      # the first-launch screens
BACK_TO_START = "(back to start)"    # the app put back as the walk's first screen showed it


class Recipe:
    def __init__(self, key: str, platform: PlatformProfile) -> None:
        self._key = key
        self._platform = platform
        self._replayer: Replayer | None = None
        self._moves: list[Recorded] = []         # the moves made this time
        self._end: tuple[Observation, str, str] | None = None   # where the model said ready
        self.model = False                       # ...the model made one of them
        self.recipe: Script | None = None
        self.by_model = 0                        # times the model had a hand in it
        self.by_recipe = 0                       # ...and those the recipe did alone

    def begin(self) -> None:
        """The app has just been opened (or reset): the moves begin."""
        self._moves, self._end, self.model = [], None, False
        if self._replayer is not None:
            self._replayer.begin(self._key)

    def next(self, obs: Observation) -> Turn | None:
        """The recipe's move on this screen, or None when the model must decide."""
        if self._replayer is None:
            return None
        return self._replayer.next(self._key, obs)

    def decided(self) -> None:
        """The model decided this move."""
        self.model = True

    def missed(self) -> None:
        """A move of the recipe did not reach the phone: the model decides the next one."""
        if self._replayer is not None:
            self._replayer.missed(self._key)

    def made(self, move: Recorded) -> None:
        """A move reached the phone."""
        self._moves.append(move)

    def end(self, obs: Observation, name: str, state: JourneyState, note: str) -> None:
        """The moves are over, on `obs`. Only an end where the app is ready can become a
        recipe; whether it does is for `settle`."""
        self._end = (obs, name, note) if state is JourneyState.COMPLETED else None

    def settle(self, worked: bool) -> None:
        """The walk says whether what was done worked. Where it did and the model made a
        move, these moves (with the old recipe's that did not show this time) are the
        recipe from now on. Where it did not, the recipe stays as it was."""
        end, self._end = self._end, None
        if not worked or end is None:
            return
        if not self.model and self.recipe is not None:
            self.by_recipe += 1
            return
        self.by_model += 1
        old = self.recipe.moves if self.recipe is not None else ()
        obs, name, note = end
        self.recipe = Script(moves=_merge(old, self._moves, self._platform), end=obs,
                             end_name=name, outcome=note)
        self._replayer = Replayer({self._key: self.recipe}, self._platform, optional=True)

    def note(self) -> dict[str, Any]:
        """For run.json: how long the recipe is and how often each did it."""
        return {"moves": len(self.recipe.moves) if self.recipe else 0,
                "by_model": self.by_model, "by_recipe": self.by_recipe}


def _merge(old: tuple[Recorded, ...], new: list[Recorded],
           platform: PlatformProfile) -> tuple[Recorded, ...]:
    """The moves made this time, with each move of the old recipe whose screen did not
    show this time put back where it stood: before the first move made this time on a
    screen that came after it in the old recipe."""
    out = list(new)

    def shown(move: Recorded) -> bool:
        return any(platform.same_frame(move.screen.elements, m.screen.elements) for m in out)

    for at, move in enumerate(old):
        if shown(move):
            continue
        later = old[at + 1:]
        place = next((i for i, m in enumerate(out)
                      if any(platform.same_frame(m.screen.elements, o.screen.elements)
                             for o in later)), len(out))
        out.insert(place, move)
    return tuple(out)
