"""
The mouse on the encoder in Play: a drag turns it, a click on the knob pushes it, holding the knob holds it down, a
click on an LED turns it until the ring lights the LED (the LEDs at the ends: all the way), holding an LED turns on.
"""

from dataclasses import replace

import pytest
from PyQt6.QtCore import QPointF
from pytestqt.qtbot import QtBot

from tests.support.gui import led_point
from xtouch_daemon.gui.domain.looks import DARK
from xtouch_daemon.gui.quick.device import encoder_hand
from xtouch_daemon.gui.quick.device.encoder_hand import EXTRA_TURNS, HOLD_MS, EncoderHand
from xtouch_daemon.gui.quick.device.geometry import ENCODER, RING_LEDS
from xtouch_daemon.gui.quick.device.strip import guide_led
from xtouch_daemon.hardware import protocol
from xtouch_daemon.live.messages import StripState
from xtouch_daemon.strips.knobs import balance_ring

DRAG = 5.0


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    # turned towards an LED a step every 5 ms, not 60
    monkeypatch.setattr(encoder_hand, "TURN_MS", 5)


class Balance:
    """An encoder on the balance, in steps of 5 % (as the daemon turns it): the ring as the daemon shows it."""

    def __init__(self, steps_per_side: int = 20, ends: bool = True) -> None:
        self.value = 0
        self.side = steps_per_side
        self.lights_ends = ends
        self.pushes: list[bool] = []
        self.turns: list[int] = []

    def turn(self, steps: int) -> None:
        self.turns.append(steps)
        self.value = max(-self.side, min(self.side, self.value + steps))

    def position(self) -> int:
        return balance_ring(self.value / self.side)[0]

    def ends(self) -> bool:
        return self.lights_ends and balance_ring(self.value / self.side)[1]


def hand_on(balance: Balance) -> EncoderHand:
    return EncoderHand(balance.turn, balance.pushes.append, balance.position, balance.ends)


def test_a_click_on_an_led_turns_until_the_ring_lights_it(qtbot: QtBot) -> None:
    balance = Balance()
    hand = hand_on(balance)
    hand.press(led_point(9))
    # nothing yet: it may still become a drag
    assert balance.turns == []
    hand.release()
    qtbot.waitUntil(lambda: balance.position() == 9 and not hand._repeat.isActive())
    assert set(balance.turns) == {1}
    # the LED at the end: all the way, until the LEDs at the ends light
    hand.press(led_point(12))
    hand.release()
    qtbot.waitUntil(lambda: balance.value == 20)
    assert balance.ends()
    hand.press(led_point(0))
    hand.release()
    qtbot.waitUntil(lambda: balance.value == -20)


def test_an_end_led_of_a_ring_without_ends_turns_as_far_as_it_goes(qtbot: QtBot) -> None:
    balance = Balance(ends=False)
    hand = hand_on(balance)
    hand.press(led_point(12))
    hand.release()
    qtbot.waitUntil(lambda: not hand._repeat.isActive(), timeout=10_000)
    assert balance.value == 20
    # it gave up after a few steps more at the last position
    assert len(balance.turns) == 20 + EXTRA_TURNS


def test_a_drag_from_an_led_turns_and_aims_at_nothing(qtbot: QtBot) -> None:
    balance = Balance()
    hand = hand_on(balance)
    start = led_point(3)
    hand.press(start)
    hand.move(start + QPointF(DRAG, 0), DRAG)
    assert hand.dragging
    hand.move(start + QPointF(DRAG + 4 * encoder_hand.DRAG_STEP, 0), DRAG)
    # the guide: how far it turned, in steps
    assert hand.turned == (DRAG + 4 * encoder_hand.DRAG_STEP) / encoder_hand.DRAG_STEP
    hand.release()
    assert not hand.dragging
    assert sum(balance.turns) == 5
    qtbot.wait(3 * encoder_hand.TURN_MS)
    assert sum(balance.turns) == 5


def test_holding_an_led_turns_on_after_a_moment(qtbot: QtBot) -> None:
    balance = Balance()
    hand = hand_on(balance)
    hand.press(led_point(11))
    qtbot.wait(HOLD_MS // 2)
    assert balance.turns == []
    qtbot.waitUntil(lambda: balance.position() == 11)
    hand.release()
    turned = len(balance.turns)
    qtbot.wait(3 * encoder_hand.TURN_MS)
    assert len(balance.turns) == turned


def test_holding_the_knob_holds_it_down(qtbot: QtBot) -> None:
    balance = Balance()
    hand = hand_on(balance)
    hand.press(ENCODER)
    qtbot.waitUntil(lambda: balance.pushes == [True])
    hand.release()
    assert balance.pushes == [True, False]
    assert balance.turns == []


def test_a_drag_stops_at_the_end_of_the_balance(qtbot: QtBot) -> None:
    # all the way to the right is 20 steps; the drag goes on for 30: the pointer stops where the balance does
    balance = Balance()
    hand = hand_on(balance)
    start = QPointF(ENCODER)
    hand.press(start)
    hand.move(start + QPointF(DRAG, 0), DRAG)
    far = start + QPointF(30 * encoder_hand.DRAG_STEP, 0)
    hand.move(far, DRAG)
    assert balance.value == 20
    assert sum(balance.turns) == 20
    assert hand.turned == 20
    # on past the end, nothing turns and the pointer stays
    hand.move(far + QPointF(10 * encoder_hand.DRAG_STEP, 0), DRAG)
    assert sum(balance.turns) == 20
    assert hand.turned == 20
    # back turns back at once
    hand.move(far + QPointF(9 * encoder_hand.DRAG_STEP, 0), DRAG)
    assert balance.value == 19
    assert hand.turned == 19


def test_a_drag_on_a_ring_without_ends_turns_on(qtbot: QtBot) -> None:
    balance = Balance(ends=False)
    hand = hand_on(balance)
    start = QPointF(ENCODER)
    hand.press(start)
    hand.move(start + QPointF(DRAG, 0), DRAG)
    hand.move(start + QPointF(30 * encoder_hand.DRAG_STEP, 0), DRAG)
    # it can't tell the end: every step goes to the device, which keeps the value at its end
    assert sum(balance.turns) == 30
    assert balance.value == 20


def ring(position: int, mode: str, center: bool = False) -> StripState:
    return replace(DARK, ring=position, ring_mode=mode, ring_center=center)


@pytest.mark.parametrize(
    ("value", "led"),
    [(0, 6), (1, 7), (19, 10), (20, 12), (-1, 5), (-19, 2), (-20, 0)],
)
def test_the_pointer_of_a_drag_points_at_the_led_that_ends_the_balance(value: int, led: int) -> None:
    # the center at the top, the LEDs of the ends at 100 %: where the ring lights, never somewhere in between
    position, center = balance_ring(value / 20)
    assert guide_led(ring(position, "boost_cut", center)) == led


def test_the_pointer_of_a_drag_points_at_the_end_of_a_volume_and_at_a_dot() -> None:
    assert guide_led(ring(1, "wrap")) == 1
    assert guide_led(ring(protocol.RING_MAX, "wrap")) == RING_LEDS - 2
    assert guide_led(ring(4, "dot")) == 4


def test_a_ring_without_a_value_lets_the_pointer_turn_with_the_drag() -> None:
    assert guide_led(ring(0, "wrap")) is None
    assert guide_led(ring(5, "spread")) is None
