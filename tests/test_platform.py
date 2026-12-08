"""The platform profiles: what differs from Android to iOS, kept out of generic code."""

from a11y_lens.screenreader import announce
from journey_core.platform import ANDROID, COMPOSE, IOS
from journey_core.testing import el

APP = "com.example"












def test_the_compose_outer_box_rule_holds_on_android_only() -> None:
    """Compose wraps a card in a pressable box of the same size: on Android the card is
    the one stop; a platform without that toolkit reads the outer box as its own stop."""
    assert COMPOSE.same_size_wrapper
    assert ANDROID.wraps_same_size()
    assert not IOS.wraps_same_size()
    box = (100, 300, 980, 400)
    outer = el(0, "", cls="android.view.View", bounds=box)
    card = el(1, "Today's article", cls="android.view.View", bounds=box)
    assert [s.index for s in announce([outer, card], ANDROID)] == [1]
    assert [s.index for s in announce([outer, card], IOS)] == [0, 1]




