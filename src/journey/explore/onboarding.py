"""The app's first-launch screens, as a recipe.

An app whose data was cleared between journeys shows its onboarding again (its welcome
pages, a region to pick, a prompt to sign up that is declined). The first time in a walk
the model takes it through them under the guard, as for any first launch (no sign-in,
optional prompts declined), and the moves it made are kept as a recipe. The next times
the recipe is followed (journey.explore.replay): each move only on the screen it was made
on, each one checked by the guard like any other. Where the screen differs, the model
decides, and the onboarding it then finishes becomes the recipe.

The recipe ends where the model said the app was ready. A recipe followed to that screen
says the app is ready by itself; a recipe that met another screen hands the end back to
the model.
"""

from typing import Any

from journey.explore.replay import Recorded, Replayer, Script
from journey.explore.turn import JourneyState, Turn
from journey.platform import PlatformProfile
from journey.screen import Observation

KEY = "(onboarding)"             # the recipe's name in its replayer


class Onboarding:
    def __init__(self, platform: PlatformProfile) -> None:
        self._platform = platform
        self._replayer: Replayer | None = None
        self._moves: list[Recorded] = []         # the moves of the onboarding under way
        self._model = False                      # ...the model made one of them
        self.recipe: Script | None = None
        self.by_model = 0                        # onboardings the model had a hand in
        self.by_recipe = 0                       # ...and those the recipe made alone

    def begin(self) -> None:
        """The app has just been opened: its first-launch screens begin."""
        self._moves, self._model = [], False
        if self._replayer is not None:
            self._replayer.begin(KEY)

    def next(self, obs: Observation) -> Turn | None:
        """The recipe's move on this screen, or None when the model must decide."""
        if self._replayer is None:
            return None
        return self._replayer.next(KEY, obs)

    def decided(self) -> None:
        """The model decided this move."""
        self._model = True

    def missed(self) -> None:
        """A move of the recipe did not reach the phone: the model decides the next one."""
        if self._replayer is not None:
            self._replayer.missed(KEY)

    def made(self, move: Recorded) -> None:
        """A move reached the phone."""
        self._moves.append(move)

    def end(self, obs: Observation, name: str, state: JourneyState, note: str) -> None:
        """The first-launch screens are over. Where the app is ready and the model made a
        move, these moves are the recipe from now on."""
        if state is not JourneyState.COMPLETED:
            return                               # not ready: nothing to follow next time
        if not self._model and self.recipe is not None:
            self.by_recipe += 1
            return
        self.by_model += 1
        self.recipe = Script(moves=tuple(self._moves), end=obs, end_name=name, outcome=note)
        self._replayer = Replayer({KEY: self.recipe}, self._platform)

    def note(self) -> dict[str, Any]:
        """For run.json: how long the recipe is and how often each did the onboarding."""
        return {"moves": len(self.recipe.moves) if self.recipe else 0,
                "by_model": self.by_model, "by_recipe": self.by_recipe}
