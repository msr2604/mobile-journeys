"""Stand-ins for the outside world: a scripted model, a clock you move by hand, and a phone
that is a small state machine. Tests use these instead of mocks, so they read like the
real thing."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from journey.errors import LLMError
from journey.llm import Reply, Request
from journey.screen import Element, Observation

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
KEYBOARD_TOP = 1500              # where the fake phone's keyboard begins, when it is up


class FakeClock:
    """Monotonic seconds and wall time that only move when told to."""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds

    def now(self) -> datetime:
        return datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=self.t)


class FakeLLM:
    """Answers from a function of the request, and remembers every request."""

    def __init__(self, answer: Callable[[Request], dict[str, Any] | Exception],
                 clock: FakeClock | None = None, seconds: float = 0.0,
                 cost_usd: float = 0.0) -> None:
        self._answer = answer
        self._clock = clock
        self._seconds = seconds
        self._cost = cost_usd
        self.requests: list[Request] = []

    def ask(self, request: Request) -> Reply:
        self.requests.append(request)
        if self._clock is not None:
            self._clock.advance(self._seconds)
        answer = self._answer(request)
        if isinstance(answer, Exception):
            raise answer
        return Reply(data=answer, model="fake", seconds=self._seconds, cost_usd=self._cost)


def failing(message: str = "boom") -> LLMError:
    return LLMError(message)


def el(index: int, label: str, *, cls: str = "android.widget.Button", clickable: bool = True,
       bounds: tuple[int, int, int, int] | None = None, package: str = "com.example",
       **more: Any) -> Element:
    top = 300 + index * 120
    return Element(index=index, cls=cls, text=label, package=package, clickable=clickable,
                   bounds=bounds or (100, top, 980, top + 100), **more)


@dataclass
class FakeScreen:
    name: str
    elements: list[Element]
    showing: tuple[str, ...] = ()
    # label tapped -> name of the next screen
    taps: dict[str, str] = field(default_factory=dict)
    foreground: str = "com.example"
    # label tapped -> (the app's own setting, its new value): a language, a region, a sort
    sets: dict[str, tuple[str, str]] = field(default_factory=dict)


ONBOARDED = "onboarded"           # the app's own flag: its first-launch screens were done


class FakePhone:
    """A phone whose app is a handful of screens linked by taps.

    `onboarding`: the screen the app opens on while its first-launch screens are not done
    (the app's own setting ONBOARDED, kept in `prefs`, says they are). Clearing the app's
    data empties `prefs`, so they show again."""

    serial = "emulator-test"

    def __init__(self, screens: list[FakeScreen], start: str, package: str = "com.example",
                 onboarding: str = "") -> None:
        self.screens = {s.name: s for s in screens}
        self.start = start
        self.onboarding = onboarding
        self.package = package
        self.current = start
        self.history: list[str] = [start]
        self.visited: set[str] = {start}     # every screen ever shown; never reset
        self.inputs: list[str] = []
        self.typed: list[str] = []
        self.cleared: list[int] = []         # characters each clear deleted
        self.keyboard = False
        self.looks_with_picture = 0
        self.settings: dict[tuple[str, str], str] = {}
        self.setting_log: list[tuple[str, str, str]] = []
        self.night = "no"
        self.language: str | None = ""       # the app's language; None: the phone cannot say
        self.locale = "en-US"                # the phone's own language; "": cannot be read
        self.signed_in: tuple[str, ...] = ()  # the kind of each account on the phone
        self.overlays: list[Element] = []    # what other packages' windows show over the app
        self.saved: list[str] = []           # the emulator's snapshots
        self.prefs: dict[str, str] = {}      # the app's own settings; survive a restart
        self.granted: set[str] = set()       # the app's runtime permissions
        self.cleared_apps: list[str] = []    # every package whose data was cleared
        self._states: dict[str, dict[str, Any]] = {}     # what each saved snapshot holds

    # ---- Device -------------------------------------------------------------------
    def observe(self, screenshot: bool = True) -> Observation:
        self.looks_with_picture += screenshot
        screen = self.screens[self.current]
        return Observation(png=PNG if screenshot else b"", elements=tuple(screen.elements),
                           foreground=screen.foreground, size=(1080, 2400),
                           keyboard=self.keyboard,
                           keyboard_top=KEYBOARD_TOP if self.keyboard else 0,
                           overlays=tuple(self.overlays))

    def units_per_pixel(self) -> float | None:
        return None                          # as a phone that cannot say its density

    def tap(self, x: int, y: int) -> None:
        self.inputs.append(f"tap {x},{y}")
        screen = self.screens[self.current]
        hits = [e for e in screen.elements if e.contains(x, y)]
        if hits:
            target = min(hits, key=lambda e: e.area)
            if target.label in screen.sets:
                key, value = screen.sets[target.label]
                self.prefs[key] = value
            self._go(screen.taps.get(target.label, self.current))

    def long_press(self, x: int, y: int) -> None:
        self.inputs.append(f"long_press {x},{y}")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 400) -> None:
        self.inputs.append(f"swipe {x1},{y1}->{x2},{y2}")

    def type_text(self, text: str) -> None:
        self.inputs.append(f"type {text}")
        self.typed.append(text)

    def clear_text(self, chars: int) -> None:
        self.inputs.append(f"clear {chars}")
        self.cleared.append(chars)

    def press_back(self) -> None:
        self.inputs.append("back")
        if self.keyboard:
            self.keyboard = False
        elif len(self.history) > 1:
            self.history.pop()
            self.current = self.history[-1]

    def press_enter(self) -> None:
        self.inputs.append("enter")

    def hide_keyboard(self) -> bool:
        was, self.keyboard = self.keyboard, False
        return was

    def launch(self, package: str) -> None:
        self.inputs.append("launch")
        first = self._first_screen()
        self.current, self.history = first, [first]

    def stop(self, package: str) -> None:
        self.inputs.append("stop")

    def foreground(self) -> str:
        return self.screens[self.current].foreground

    def showing(self, package: str) -> tuple[str, ...]:
        return self.screens[self.current].showing

    # ---- what walks made for modules ask of a phone - --------------------------------
    def get_setting(self, namespace: str, key: str) -> str:
        return self.settings.get((namespace, key), "")

    def put_setting(self, namespace: str, key: str, value: str) -> None:
        self.setting_log.append((namespace, key, value))
        self.settings[namespace, key] = value

    def night_mode(self) -> str:
        return self.night

    def set_night_mode(self, value: str) -> None:
        self.setting_log.append(("night", "", value))
        self.night = value

    def save_snapshot(self, name: str) -> None:
        self.inputs.append(f"save {name}")
        self.saved.append(name)
        self._states[name] = self._state()

    def snapshots(self) -> list[str]:
        return list(self.saved)

    def load_snapshot(self, name: str) -> None:
        self.inputs.append(f"load {name}")
        self.current, self.history = self.start, [self.start]
        state = self._states.get(name)
        if state is not None:                # one saved here: the phone as it was then
            self.settings, self.prefs = dict(state["settings"]), dict(state["prefs"])
            self.night, self.language = state["night"], state["language"]
            self.granted = set(state["granted"])

    def phone_language(self) -> str:
        return self.locale

    def accounts(self) -> tuple[str, ...]:
        return self.signed_in

    def app_language(self, package: str) -> str | None:
        return self.language

    def set_app_language(self, package: str, tags: str) -> None:
        self.setting_log.append(("language", package, tags))
        self.language = tags

    def granted_permissions(self, package: str) -> tuple[str, ...]:
        return tuple(sorted(self.granted)) if package == self.package else ()

    def clear_app_data(self, package: str, grant: tuple[str, ...] = ()) -> None:
        """As `pm clear`, then `pm grant` for each of `grant`."""
        self.inputs.append(f"clear-data {package}")
        self.cleared_apps.append(package)
        if package == self.package:
            self.prefs, self.granted = {}, set(grant)

    def installed(self, package: str) -> bool:
        return package == self.package

    def app_version(self, package: str) -> str:
        return "1.0"

    def close(self) -> None:
        self.inputs.append("close")

    # ---- helpers ------------------------------------------------------------------
    def _state(self) -> dict[str, Any]:
        return {"settings": dict(self.settings), "prefs": dict(self.prefs),
                "night": self.night, "language": self.language, "granted": set(self.granted)}

    def _first_screen(self) -> str:
        """Where the app opens: its first-launch screens until they were done."""
        return self.onboarding if self.onboarding and ONBOARDED not in self.prefs \
            else self.start

    def _go(self, name: str) -> None:
        if name != self.current:
            self.current = name
            self.history.append(name)
            self.visited.add(name)
