"""The explorer looks at a screen only once it has stopped changing."""

from journey_core.screen import Element, Observation
from journey_core.testing import FakeClock, el
from journey_walker.explore.settle import settled_look

PNG = b"png"


def screen(*elements: Element, picture: bool = True) -> Observation:
    return Observation(png=PNG if picture else b"", elements=elements, foreground="com.example",
                       size=(1080, 2400))


class ChangingPhone:
    """A phone whose screen is whatever comes next in a script; the last one stays."""

    def __init__(self, *screens: tuple[Element, ...]) -> None:
        self._screens = list(screens)
        self.looks = 0
        self.glances = 0

    def observe(self, screenshot: bool = True) -> Observation:
        self.looks += screenshot
        self.glances += not screenshot
        elements = self._screens.pop(0) if len(self._screens) > 1 else self._screens[0]
        return screen(*elements, picture=screenshot)


class Waits:
    """A sleep that moves a clock, so "time ran out" can be tested without waiting."""

    def __init__(self) -> None:
        self.clock = FakeClock()
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.clock.advance(seconds)


def test_a_still_screen_costs_two_glances_and_one_look() -> None:
    article = (el(0, "Save"),)
    phone = ChangingPhone(article)
    waits = Waits()

    look = settled_look(phone, waits.sleep, limit=3.0, now=waits.clock)

    assert (phone.looks, phone.glances, look.relooks, look.settled) == (1, 2, 0, True)
    assert waits.slept == [0.3]


def test_a_tip_that_slides_in_after_the_first_look_is_in_the_look_that_is_used() -> None:
    article = (el(0, "Save"),)
    with_tip = (el(0, "Save"), el(1, "Customize your toolbar"), el(2, "Got it"))
    phone = ChangingPhone(article, with_tip)
    waits = Waits()

    look = settled_look(phone, waits.sleep, limit=3.0, now=waits.clock)

    assert [e.label for e in look.obs.elements] == ["Save", "Customize your toolbar", "Got it"]
    assert look.obs.png == PNG                       # a full look, not the glance
    assert (look.relooks, look.settled) == (1, True)


def test_a_list_that_is_still_scrolling_counts_as_changing() -> None:
    moving = (el(0, "Moon", bounds=(0, 900, 1080, 1000)),)
    at_rest = (el(0, "Moon", bounds=(0, 400, 1080, 500)),)
    phone = ChangingPhone(moving, at_rest)
    waits = Waits()

    look = settled_look(phone, waits.sleep, limit=3.0, now=waits.clock)

    assert look.obs.elements[0].bounds == (0, 400, 1080, 500)
    assert look.relooks == 1


def test_a_screen_that_never_rests_is_used_as_it_is_when_time_runs_out() -> None:
    frames = [(el(0, "frame" + "." * n),) for n in range(200)]
    phone = ChangingPhone(*frames)
    waits = Waits()

    look = settled_look(phone, waits.sleep, limit=1.0, now=waits.clock)

    assert look.settled is False
    assert sum(waits.slept) <= 1.3                         # it gave up on time
    assert look.obs.png == PNG


def test_it_stops_even_if_the_clock_never_moves() -> None:
    frames = [(el(0, "frame" + "." * n),) for n in range(200)]
    phone = ChangingPhone(*frames)

    look = settled_look(phone, lambda seconds: None, limit=1.0, now=lambda: 0.0)

    assert look.settled is False
    assert phone.glances == 4                        # bounded by tries, not only by time


def test_waiting_can_be_turned_off() -> None:
    phone = ChangingPhone((el(0, "Save"),))
    waits = Waits()

    look = settled_look(phone, waits.sleep, limit=0, now=waits.clock)

    assert (phone.looks, phone.glances, waits.slept, look.relooks) == (1, 0, [], 0)


def test_a_changing_screen_is_watched_with_glances_and_photographed_once() -> None:
    """The screenshot is the slow part of a look: a loading page must not cost one per try."""
    loading = [(el(0, "loading" + "." * n),) for n in range(3)]
    phone = ChangingPhone(*loading, (el(0, "Moon"),))
    waits = Waits()

    look = settled_look(phone, waits.sleep, limit=3.0, now=waits.clock)

    assert phone.looks == 1                          # one screenshot, at rest
    assert look.obs.elements[0].label == "Moon"
    assert look.relooks == 3


def test_a_screen_with_the_keyboard_up_still_settles() -> None:
    """A glance does not read the keyboard; a full look does. That alone is not a change."""

    class TypingPhone:
        looks = 0

        def observe(self, screenshot: bool = True) -> Observation:
            self.looks += screenshot
            return Observation(png=PNG if screenshot else b"", elements=(el(0, "Search"),),
                               foreground="com.example", size=(1080, 2400),
                               keyboard=screenshot)          # as the real phone reports it

    phone = TypingPhone()
    waits = Waits()
    look = settled_look(phone, waits.sleep, limit=3.0, now=waits.clock)
    assert (look.settled, look.relooks, phone.looks) == (True, 0, 1)


def test_each_full_look_is_timed_and_the_glances_are_not() -> None:
    """A slow phone shows in how long one read of its screen takes, so each one is timed;
    the clock of the wait is not used for it, and nothing else changes."""
    loading = [(el(0, "loading" + "." * n),) for n in range(2)]
    phone = ChangingPhone(*loading, (el(0, "Moon"),))
    waits = Waits()
    ticks = iter(range(100))

    look = settled_look(phone, waits.sleep, limit=3.0, now=waits.clock,
                        timer=lambda: 0.5 * next(ticks))

    assert look.reads == (0.5,) * phone.looks        # one time per picture, none per glance
    assert phone.looks == 1
    assert settled_look(phone, waits.sleep, limit=0, timer=lambda: 0.0).reads == (0.0,)


MAP = el(0, "Map", cls="android.view.View", bounds=(0, 200, 1080, 2000))


def live_map(minute: int, marker_x: int) -> tuple[Element, ...]:
    """A route map with a vehicle moving on it and a countdown to the next arrival."""
    return (MAP, el(1, "Bus 44", cls="android.view.View",
                    bounds=(marker_x, 900, marker_x + 60, 960)),
            el(2, f"Arrives in {minute} min", clickable=False, bounds=(40, 2050, 700, 2110)),
            el(3, "Stops", bounds=(760, 2050, 1040, 2110)))


def test_a_live_map_settles_although_a_marker_moves_and_a_countdown_ticks() -> None:
    """A screen that is alive never stops changing element by element. Its structure does
    hold still: the moving stays in a small area, and the countdown only ticks."""
    phone = ChangingPhone(*(live_map(9 - n % 3, 300 + 40 * n) for n in range(30)))
    waits = Waits()

    look = settled_look(phone, waits.sleep, limit=3.0, now=waits.clock)

    assert (look.settled, look.relooks, phone.looks) == (True, 0, 1)
    assert look.restless                          # seen changing, in a way that is let pass


def test_a_still_screen_is_not_called_restless() -> None:
    look = settled_look(ChangingPhone(live_map(5, 300)), Waits().sleep, limit=3.0)
    assert look.settled
    assert not look.restless


def test_a_label_that_says_something_else_or_a_new_element_is_still_a_change() -> None:
    """Only numbers ticking and small moves are let pass: new words are new content."""
    loading = (MAP, el(1, "Loading arrivals", clickable=False, bounds=(40, 2050, 700, 2110)))
    loaded = (MAP, el(1, "Arrives in 4 min", clickable=False, bounds=(40, 2050, 700, 2110)))
    look = settled_look(ChangingPhone(loading, loaded), Waits().sleep, limit=3.0)
    assert look.relooks == 1
    assert look.obs.elements[1].label == "Arrives in 4 min"
    badge = (*loaded, el(2, "New", bounds=(900, 300, 960, 340)))
    look = settled_look(ChangingPhone(loaded, badge), Waits().sleep, limit=3.0)
    assert look.relooks == 1
    assert len(look.obs.elements) == 3
