import asyncio
import contextlib
from collections.abc import AsyncIterator

import pytest

from tests.support.hardware import RecordingSurface
from tests.support.simulator import MemoryPort
from tests.support.waiting import until
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware import surface as surface_module
from xtouch_daemon.hardware.protocol import Button, Color, RingMode
from xtouch_daemon.hardware.selftest import TestBench, run_selftest
from xtouch_daemon.hardware.surface import Surface


class TestSurface(RecordingSurface):
    __test__ = False

    def __init__(self) -> None:
        super().__init__()
        self.opened = self.closed = False

    def open(self) -> None:
        self.opened = True

    async def close(self) -> None:
        self.closed = True


async def test_the_test_lights_everything_moves_the_faders_and_leaves_the_device_dark() -> None:
    surface = TestSurface()
    lines: list[str] = []

    await run_selftest("X-Touch-Ext", lines.append, show_events=False, surface=surface, step=0)

    assert surface.opened
    assert surface.closed
    assert lines[0].startswith("Connected to X-Touch-Ext.")
    assert lines[-1].startswith("Done:")
    for strip in surface.strips:
        assert protocol.lcd_text(strip.index, 0, "X-Touch") in surface.sent
        assert protocol.led(strip.index, Button.REC, protocol.Led.ON) in surface.sent
        assert surface.meters(strip.index)[-1] == protocol.METER_MAX
        assert protocol.FADER_MAX in surface.faders(strip.index)
        assert surface.faders(strip.index)[-1] == 0
        assert strip.color == Color.BLACK
        assert strip.text == ["", ""]


@contextlib.asynccontextmanager
async def bench_on(port: MemoryPort, lines: list[str]) -> AsyncIterator[TestBench]:
    """The test bench on a surface that runs with the simulated device."""
    surface = Surface(port=port)
    task = asyncio.create_task(surface.run())
    await until(lambda: surface.connected)
    await surface.settled()
    bench = TestBench(surface, surface.strips, lines.append)
    bench.start()
    surface.on_event = bench.handle
    yield bench
    bench.close()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.fixture
def port(monkeypatch: pytest.MonkeyPatch) -> MemoryPort:
    monkeypatch.setattr(surface_module, "SCAN_INTERVAL", 0.01)
    return MemoryPort()


async def test_the_encoder_edits_the_ring_its_mode_the_color_and_the_fader(port: MemoryPort) -> None:
    lines: list[str] = []
    async with bench_on(port, lines):
        device = port.device
        strip = device.strips[0]
        # the ring, wrapping around below 0
        port.send(device.turn(0, 2))
        await until(lambda: strip.ring == (8, RingMode.DOT, False))
        assert device.text(0)[1] == "ring 8 "
        port.send(device.turn(0, -9))
        await until(lambda: strip.ring == (11, RingMode.DOT, False))

        # its mode: each of the 4 without and with the LED below the ring
        port.send(device.push(0, True))
        port.send(device.push(0, False))
        await until(lambda: device.text(0)[1] == "> mode ")
        port.send(device.turn(0, 3))
        await until(lambda: strip.ring == (11, RingMode.BOOST_CUT, True))
        assert device.text(0)[1] == "boost+c"
        port.send(device.turn(0, 4))
        await until(lambda: strip.ring == (11, RingMode.SPREAD, True))
        assert device.text(0)[1] == "sprd+c "

        # the color of the LCD
        port.send(device.push(0, True))
        port.send(device.turn(0, 1))
        await until(lambda: strip.color == Color.GREEN)
        assert device.text(0)[1] == "green  "

        # the motor, and the meter follows
        port.send(device.push(0, True))
        port.send(device.turn(0, 6))
        await until(lambda: round(strip.fader) == protocol.fader_value(0.6))
        assert device.text(0)[1] == "fad 60%"
        assert device.meter(0) == round(0.6 * protocol.METER_MAX)
        # held up: the device lets a meter fall by itself
        await asyncio.sleep(2)
        assert device.meter(0) == round(0.6 * protocol.METER_MAX)

        # back to the ring
        port.send(device.push(0, True))
        await until(lambda: device.text(0)[1] == "> ring ")
        assert "strip 1: encoder +6: fad 60%" in lines
