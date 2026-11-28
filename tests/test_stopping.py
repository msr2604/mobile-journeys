"""The shared stop rule: no new journey for the last two minutes."""

from fakes import FakeClock
from journey.stopping import QuietWindow


def test_it_does_not_stop_while_journeys_keep_coming() -> None:
    clock = FakeClock()
    quiet = QuietWindow(120, clock)
    for _ in range(5):
        quiet.attempt_started()
        clock.advance(100)
        quiet.attempt_finished(new_journeys=1)
        assert not quiet.should_stop()


def test_it_stops_after_two_quiet_minutes_and_a_finished_attempt() -> None:
    clock = FakeClock()
    quiet = QuietWindow(120, clock)
    quiet.attempt_started()
    clock.advance(60)
    quiet.attempt_finished(new_journeys=0)
    assert not quiet.should_stop()          # an attempt finished, but only 60 s passed
    quiet.attempt_started()
    clock.advance(70)
    quiet.attempt_finished(new_journeys=0)
    assert quiet.should_stop()
    assert quiet.quiet_for == 130


def test_a_slow_call_alone_never_ends_the_loop() -> None:
    """Ten minutes pass inside one model call: nothing has had a chance to find more yet."""
    clock = FakeClock()
    quiet = QuietWindow(120, clock)
    quiet.attempt_started()
    clock.advance(600)
    assert not quiet.should_stop()
    quiet.attempt_finished(new_journeys=0)
    assert quiet.should_stop()


def test_an_attempt_that_started_before_the_last_find_does_not_count() -> None:
    clock = FakeClock()
    quiet = QuietWindow(120, clock)
    quiet.attempt_started()                 # a slow attempt begins...
    clock.advance(10)
    quiet.restart()                         # ...something new turns up meanwhile...
    clock.advance(200)
    quiet.attempt_finished(new_journeys=0)  # ...so its empty result proves nothing
    assert not quiet.should_stop()
    quiet.attempt_started()
    quiet.attempt_finished(new_journeys=0)
    assert quiet.should_stop()


def test_an_attempt_that_got_no_answer_is_not_evidence_of_quiet() -> None:
    clock = FakeClock()
    quiet = QuietWindow(120, clock)
    quiet.attempt_started()
    clock.advance(300)                      # the network was down the whole time
    quiet.attempt_failed()
    assert not quiet.should_stop()


def test_a_new_kind_of_screen_counts_as_something_new() -> None:
    """The explorer keeps looking while it still reaches parts of the app it had not seen."""
    clock = FakeClock()
    quiet = QuietWindow(120, clock)
    for _ in range(4):
        quiet.attempt_started()
        clock.advance(100)
        quiet.attempt_finished(new_journeys=0, new_screens=1)
        assert not quiet.should_stop()
    quiet.attempt_started()
    clock.advance(130)
    quiet.attempt_finished(new_journeys=0, new_screens=0)
    assert quiet.should_stop()
