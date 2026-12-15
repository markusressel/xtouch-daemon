"""
The `Surface` against the simulated device, end to end: what the device shows after a connect, hands on its faders
(with and without a working touch sensor), and a device that is switched off and on again.
"""

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator

import pytest

from tests.support.simulator import MemoryPort
from tests.support.waiting import until
from xtouch_daemon.config.values import Pace
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware import surface as surface_module
from xtouch_daemon.hardware.protocol import Button, Color, Led
from xtouch_daemon.hardware.surface import Surface
from xtouch_daemon.live.server import strip_states
from xtouch_daemon.simulator.device import SimulatedDevice

HALF = protocol.fader_value(0.5)
QUARTER = protocol.fader_value(0.25)


@pytest.fixture
def port(monkeypatch: pytest.MonkeyPatch) -> MemoryPort:
    monkeypatch.setattr(surface_module, "SCAN_INTERVAL", 0.01)
    # the device reports the touch of a quick hand late, like the real one
    monkeypatch.setattr(surface_module, "TOUCH_GRACE", 0.3)
    return MemoryPort()


@contextlib.asynccontextmanager
async def running(port: MemoryPort) -> AsyncIterator[Surface]:
    """
    A surface that runs with the simulated device, strip 2 showing something. Not a fixture: async fixtures don't run
    on the fake clock of the test (looptime), which the device's time follows.
    """
    surface = Surface(port=port)
    surface.strips[1].set_text(0, "Buds")
    surface.strips[1].set_color(Color.GREEN)
    surface.strips[1].set_led(Button.MUTE, Led.ON)
    surface.strips[1].set_fader(0.5)
    task = asyncio.create_task(surface.run())
    await until(lambda: surface.connected)
    await surface.settled()
    await until(lambda: fader(port.device, 1) == HALF)
    yield surface
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def fader(device: SimulatedDevice, strip: int) -> int:
    return round(device.strips[strip].fader)


async def test_after_a_connect_the_device_shows_what_the_strips_show(port: MemoryPort) -> None:
    async with running(port):
        device = port.device
        assert device.text(1)[0] == "Buds".ljust(protocol.LCD_CELL_WIDTH)
        assert device.strips[1].color == Color.GREEN
        assert device.strips[1].leds[Button.MUTE] == Led.ON
        assert device.strips[0].color == Color.BLACK


async def test_a_hand_on_a_fader_arrives_and_the_motor_goes_back_when_it_lets_go(port: MemoryPort) -> None:
    async with running(port) as surface:
        events: list[protocol.StripEvent] = []
        surface.on_event = events.append
        device = port.device

        port.send(device.touch(1, True))
        port.send(device.move(1, 0.25))
        assert events == [protocol.FaderTouched(1, True), protocol.FaderMoved(1, QUARTER)]
        port.send(device.touch(1, False))

        # nothing took the move: the fader goes back to its value
        await until(lambda: fader(device, 1) == HALF)
        assert events[-1] == protocol.FaderTouched(1, False)


async def test_the_moves_of_a_quick_hand_count_once_its_touch_arrives(port: MemoryPort) -> None:
    async with running(port) as surface:
        events: list[protocol.StripEvent] = []
        surface.on_event = events.append

        port.send(port.device.move(1, 0.25))
        assert events == []

        await until(lambda: bool(events))
        assert events == [protocol.FaderTouched(1, True), protocol.FaderMoved(1, QUARTER)]


async def test_a_fader_without_a_touch_sensor_takes_moves_as_touches(
    port: MemoryPort, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TOUCHLESS_STARTUP", 0.0)
    monkeypatch.setattr(surface_module, "TOUCHLESS_LET_GO", 0.05)
    port.device.broken_touch = {1}
    async with running(port) as surface:
        surface.touchless = frozenset({1})
        events: list[protocol.StripEvent] = []
        surface.on_event = events.append

        port.send(port.device.move(1, 0.25))
        assert events == [protocol.FaderTouched(1, True), protocol.FaderMoved(1, QUARTER)]

        await until(lambda: events[-1] == protocol.FaderTouched(1, False))
        await until(lambda: fader(port.device, 1) == HALF)


async def test_a_fader_that_a_hand_moves_without_a_touch_is_marked_and_then_touchless(
    port: MemoryPort, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TOUCHLESS_STARTUP", 0.0)
    port.device.broken_touch = {1}
    async with running(port) as surface:
        surface.auto_touchless = False
        changes: list[None] = []
        surface.on_change = lambda: changes.append(None)
        for move in range(3):
            assert surface.broken_touch == frozenset()
            # the hand moves it, no touch comes: the motor puts it back
            port.send(port.device.move(1, 0.1 if move % 2 else 0.9))
            await until(lambda: fader(port.device, 1) == HALF)
            # the touch watch counts it once it knows no other fader moved at the same time
            await asyncio.sleep(1.1)
        assert surface.broken_touch == {1}
        assert changes

        # with `auto_touchless` it works without a touch: a move is the touch
        surface.auto_touchless = True
        assert surface.broken_touch == frozenset()
        assert surface.touchless == {1}
        events: list[protocol.StripEvent] = []
        surface.on_event = events.append
        port.send(port.device.move(1, 0.25))
        assert events == [protocol.FaderTouched(1, True), protocol.FaderMoved(1, QUARTER)]


async def test_a_device_switched_off_and_on_shows_everything_again(port: MemoryPort) -> None:
    async with running(port) as surface:
        events: list[protocol.StripEvent] = []
        connections: list[bool] = []
        surface.on_event = events.append
        surface.on_connection = connections.append
        device = port.device

        port.unplug()
        assert connections == [False]
        port.plug()
        await until(lambda: connections == [False, True])
        await surface.settled()

        # it went dark and its faders went down by themselves: no hand did that, so they come back
        await until(lambda: fader(device, 1) == HALF and not device.strips[1].moving)
        assert device.text(1)[0] == "Buds".ljust(protocol.LCD_CELL_WIDTH)
        assert device.strips[1].color == Color.GREEN
        assert events == []


async def test_the_show_runs_a_wave_over_the_faders_of_the_device_and_back_at_the_end(
    port: MemoryPort, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TIME_SCALE", 1.0)
    surface = Surface(port=port)
    surface.startup = surface.shutdown = Pace("show", delay=0.06, step=0.03, fader=0.6)
    surface.strips[1].set_text(0, "Buds")
    surface.strips[1].set_fader(0.5)
    device = port.device
    peak = protocol.fader_value(0.6)
    task = asyncio.create_task(surface.run())
    await until(lambda: surface.connected)

    # half way through the first strip: at the top and lit white; the strips on the right still at rest
    await asyncio.sleep(0.38)
    assert abs(fader(device, 0) - peak) < protocol.fader_value(0.01)
    assert device.strips[0].color == Color.WHITE
    assert device.strips[0].ring[0] == protocol.RING_MAX
    assert fader(device, 7) == 0
    # the live view tells where the wave has the faders, not a glide from where they were before it
    states = strip_states(surface, time.monotonic())
    assert states[1].glide is None
    assert states[1].fader is not None
    assert states[1].fader == pytest.approx(device.strips[1].target / protocol.FADER_MAX, abs=0.01)
    assert states[1].fader > 0.5
    await surface.settled()
    assert fader(device, 0) == 0
    assert fader(device, 1) == HALF
    assert device.text(1)[0] == "Buds".ljust(protocol.LCD_CELL_WIDTH)
    assert all(device.meter(index) == 0 for index in range(protocol.STRIPS))

    await surface.put_away()
    await asyncio.sleep(0.1)
    assert [fader(device, index) for index in range(protocol.STRIPS)] == [0] * protocol.STRIPS
    assert all(strip.color == Color.BLACK and strip.ring[0] == 0 for strip in device.strips)
    assert device.text(1)[0] == " " * protocol.LCD_CELL_WIDTH
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
