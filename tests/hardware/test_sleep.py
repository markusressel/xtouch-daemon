"""Sleep: the strips go dark with their faders where they are, and a hand wakes what it touches."""

import asyncio

from tests.support.hardware import RecordingSurface
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Button, Color, Led
from xtouch_daemon.live.server import strip_states

MUTE_1 = bytes([0x90, 0x11, 0x7F])
"""Mute of strip 2 pressed."""
MUTE_1_UP = bytes([0x90, 0x11, 0x00])
TOUCH_1 = bytes([0x90, 0x69, 0x7F])
"""The fader of strip 2 touched."""
LET_GO_1 = bytes([0x90, 0x69, 0x00])


def _drawn(surface: RecordingSurface) -> list[tuple[str, tuple[str, str], bool]]:
    """What each strip shows on the device: its color, its LCD and whether an LED is lit."""
    return [
        (strip.color, strip.text, any(led != "off" for led in strip.leds.values()))
        for strip in strip_states(surface, surface.now())
    ]


def _show(surface: RecordingSurface) -> None:
    for strip in surface.strips:
        strip.set_color(Color.CYAN)
        strip.set_text(0, "Phones")
        strip.set_led(Button.MUTE, Led.ON)
        strip.set_ring(5)


async def test_sleep_darkens_everything_but_the_faders(surface: RecordingSurface) -> None:
    _show(surface)
    changes: list[bool] = []
    surface.sleep.on_change = lambda: changes.append(surface.sleep.asleep)

    surface.sleep.set(True)
    surface.strips[0].set_text(1, "50%")
    surface.strips[0].set_meter(10)
    surface.sent.clear()
    surface.strips[0].set_fader(0.5)
    await surface.settled()

    assert _drawn(surface) == [("off", ("", ""), False)] * protocol.STRIPS
    assert surface.faders(0)[-1] == protocol.fader_value(0.5)
    assert changes == [True]

    surface.sleep.set(False)

    # what changed meanwhile shows at once
    assert _drawn(surface)[0] == ("cyan", ("Phones", "50%"), True)
    assert _drawn(surface)[1] == ("cyan", ("Phones", ""), True)


async def test_a_press_wakes_its_strip_only_and_does_nothing_else(surface: RecordingSurface) -> None:
    _show(surface)
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    surface.sleep.set(True)

    surface._on_data(MUTE_1 + MUTE_1_UP)

    assert events == []
    assert [lit for _, _, lit in _drawn(surface)] == [False, True, *[False] * 6]
    assert surface.sleep.peeking == {1}

    # lit, the strip works as always
    surface._on_data(MUTE_1)
    assert events == [protocol.ButtonPressed(1, Button.MUTE, True)]

    await asyncio.sleep(surface.sleep.peek + 0.1)

    assert surface.sleep.asleep
    assert _drawn(surface)[1] == ("off", ("", ""), False)


async def test_a_touched_fader_wakes_its_strip_and_keeps_it_lit(surface: RecordingSurface) -> None:
    _show(surface)
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    surface.sleep.set(True)

    surface._on_data(TOUCH_1)
    await asyncio.sleep(surface.sleep.peek * 3)

    # the fader works at once, and the strip stays lit while the finger is on it
    assert events == [protocol.FaderTouched(1, True)]
    assert surface.sleep.peeking == {1}

    surface._on_data(LET_GO_1)
    await asyncio.sleep(surface.sleep.peek + 0.1)

    assert surface.sleep.peeking == frozenset()
    assert not _drawn(surface)[1][2]


async def test_wake_all_ends_sleep(surface: RecordingSurface) -> None:
    _show(surface)
    surface.sleep.wake = "all"
    surface.sleep.set(True)

    surface._on_data(MUTE_1 + MUTE_1_UP)

    assert not surface.sleep.asleep
    assert all(lit for _, _, lit in _drawn(surface))


async def test_wake_none_keeps_the_strips_dark_and_the_controls_working(surface: RecordingSurface) -> None:
    _show(surface)
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    surface.sleep.wake = "none"
    surface.sleep.set(True)

    surface._on_data(MUTE_1)

    assert events == [protocol.ButtonPressed(1, Button.MUTE, True)]
    assert not any(lit for _, _, lit in _drawn(surface))


async def test_a_reconnect_keeps_the_strips_dark(surface: RecordingSurface) -> None:
    _show(surface)
    surface.sleep.set(True)

    surface._resume()

    assert _drawn(surface) == [("off", ("", ""), False)] * protocol.STRIPS
