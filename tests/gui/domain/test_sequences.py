"""The startup and shutdown sequences as the GUI previews them: the steps and the wave of the daemon, in time."""

from dataclasses import replace

import pytest

from xtouch_daemon.config.sections import DeviceConfig
from xtouch_daemon.config.values import Pace
from xtouch_daemon.gui.domain.sequences import DARK, EXAMPLE, GLIDE, duration, states_at
from xtouch_daemon.hardware import protocol


def pace(sequence: str, startup: bool = True) -> Pace:
    return DeviceConfig.model_validate({"startup": sequence, "shutdown": sequence}).pace(startup)


@pytest.mark.parametrize("sequence", ["instant", "sweep", "curtain", "show"])
def test_a_startup_starts_dark_and_ends_with_what_the_strips_show(sequence: str):
    startup = pace(sequence)
    assert states_at(startup, True, -0.001) == [DARK] * protocol.STRIPS
    assert states_at(startup, True, duration(startup, True)) == list(EXAMPLE)


@pytest.mark.parametrize("sequence", ["instant", "sweep", "curtain", "show"])
def test_a_shutdown_starts_with_what_the_strips_show_and_ends_dark(sequence: str):
    shutdown = pace(sequence, startup=False)
    assert states_at(shutdown, False, -0.001) == list(EXAMPLE)
    assert states_at(shutdown, False, duration(shutdown, False)) == [DARK] * protocol.STRIPS


RED = tuple(replace(strip, color="red") for strip in EXAMPLE)
"""Strips that all light, so a dark one is one whose turn has not come (or has come, at shutdown)."""


def lit(sequence: Pace, startup: bool, time: float) -> list[int]:
    states = states_at(sequence, startup, time, RED)
    return [index + 1 for index, state in enumerate(states) if state.color != "off"]


def test_a_sweep_lights_one_strip_after_the_other_from_the_left_and_goes_dark_from_the_right():
    sweep = pace("sweep")
    assert lit(sweep, True, 2.5 * sweep.delay) == [1, 2, 3]
    shutdown = pace("sweep", startup=False)
    assert lit(shutdown, False, 2.5 * shutdown.delay) == [1, 2, 3, 4, 5]


def test_a_curtain_opens_from_the_middle():
    curtain = pace("curtain")
    assert lit(curtain, True, 0.5 * curtain.delay) == [4, 5]
    assert lit(curtain, True, 1.5 * curtain.delay) == [3, 4, 5, 6]


def test_a_strip_that_lights_up_glides_its_fader_to_its_value():
    instant = pace("instant")
    halfway = states_at(instant, True, GLIDE / 2)[0]
    assert halfway.color == EXAMPLE[0].color
    assert halfway.fader == pytest.approx((EXAMPLE[0].fader or 0) / 2)


def test_the_wave_of_show_turns_a_strip_white_and_lifts_its_light_and_fader():
    show = pace("show")
    # the top of the wave of the first strip: its 12th step of 24, of 30 ms each
    first = states_at(show, True, 0.35)[0]
    assert first.color == "white"
    assert first.text == ("", "")  # it tells what it is only after the wave
    assert first.ring_mode == "wrap"
    assert first.meter == protocol.METER_MAX
    assert first.ring_center  # the ring is full, its ends too
    assert first.fader == pytest.approx(show.fader, abs=0.01)
    assert all(state == "on" for state in first.leds.values())
    # the last strip waits for its turn
    assert states_at(show, True, 0.35)[-1] == DARK


def test_the_wave_at_shutdown_keeps_the_text_and_puts_the_faders_down():
    show = pace("show", startup=False)
    last = states_at(show, False, 0.01)[-1]
    assert last.color == "white"
    assert last.text == EXAMPLE[-1].text
    assert states_at(show, False, 0.719)[-1].fader == pytest.approx(0, abs=0.01)
