"""
The device as a whole: events, the connection, the startup and shutdown sequences, faders without a touch
sensor.
"""

import asyncio
import contextlib
import logging
import os
import tty
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.support.hardware import CARDS, RecordingSurface
from xtouch_daemon.config.values import FaderMotion, Pace
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware import strip as strip_module
from xtouch_daemon.hardware import surface as surface_module
from xtouch_daemon.hardware.protocol import Button, Color, Led, RingMode
from xtouch_daemon.hardware.strip import VirtualStrip, glided
from xtouch_daemon.hardware.surface import Surface
from xtouch_daemon.live.messages import StripState
from xtouch_daemon.live.server import strip_states


def test_events_of_the_device_go_to_the_handler(surface: RecordingSurface) -> None:
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append

    surface._on_data(bytes([0x90, 0x69, 0x7F, 0xE1, 0x7F, 0x7F, 0x90, 0x11, 0x7F, 0xB0, 0x12, 0x41, 0x90, 0x23, 0x7F]))

    assert events == [
        protocol.FaderTouched(1, True),
        protocol.FaderMoved(1, protocol.FADER_MAX),
        protocol.ButtonPressed(1, Button.MUTE, True),
        protocol.EncoderTurned(2, -1),
        protocol.EncoderPressed(3, True),
    ]


def test_a_failing_handler_is_logged_and_the_next_event_still_handled(
    surface: RecordingSurface, caplog: pytest.LogCaptureFixture
) -> None:
    events: list[protocol.StripEvent] = []

    def handler(event: protocol.StripEvent) -> None:
        events.append(event)
        if len(events) == 1:
            raise RuntimeError("broken")

    surface.on_event = handler
    surface._on_data(bytes([0x90, 0x10, 0x7F, 0x90, 0x10, 0x00]))

    assert len(events) == 2
    assert "broken" in caplog.text


async def test_the_motor_follows_the_handler_after_a_release(surface: RecordingSurface) -> None:
    strip = surface.strips[0]

    # the handler decides where the fader goes when it is let go
    surface.on_event = lambda event: strip.set_fader(0.75)
    surface._on_data(bytes([0x90, 0x68, 0x7F, 0x90, 0x68, 0x00]))
    await surface.settled()

    assert surface.faders(0)[-1] == protocol.fader_value(0.75)


@pytest.fixture
def device(tmp_path: Path) -> Iterator[tuple[Path, Path, int]]:
    """
    A fake sound card list and MIDI device: /dev/snd/midiC0D0 is a link to a pseudo terminal in raw mode, whose
    other end (the returned file descriptor) plays the device.
    """
    cards = tmp_path / "cards"
    cards.write_text(CARDS)
    dev = tmp_path / "snd"
    dev.mkdir()
    controller, peer = os.openpty()
    tty.setraw(peer)
    (dev / "midiC0D0").symlink_to(os.ttyname(peer))
    yield cards, dev, controller
    os.close(peer)
    os.close(controller)


def read_all(fd: int) -> bytes:
    os.set_blocking(fd, False)
    data = b""
    with contextlib.suppress(BlockingIOError):
        while chunk := os.read(fd, 65536):
            data += chunk
    return data


async def test_a_connect_shows_everything_the_strips_show(device: tuple[Path, Path, int]) -> None:
    cards, dev, controller = device
    surface = Surface(proc_asound_cards=cards, dev_snd=dev)
    surface.strips[1].set_text(0, "Buds")
    surface.strips[1].set_fader(0.5)
    surface.strips[1].set_color(Color.GREEN)
    connections: list[bool] = []
    surface.on_connection = connections.append

    assert surface.connect()
    assert surface.connected
    assert connections == [True]
    await surface.settled()
    await surface.close()

    data = read_all(controller)
    assert protocol.lcd_text(1, 0, "Buds") in data
    assert protocol.fader(1, protocol.fader_value(0.5)) in data
    assert protocol.lcd_colors([Color.BLACK, Color.GREEN, *[Color.BLACK] * 6]) in data
    # strips whose fader is not known yet don't move
    assert protocol.fader(0, 0) not in data
    # LEDs nothing turned on are turned off: the device may still show them from before
    assert all(protocol.led(index, button, Led.OFF) in data for index in range(protocol.STRIPS) for button in Button)
    assert connections == [True, False]


async def test_what_happens_on_the_device_arrives_as_events(device: tuple[Path, Path, int]) -> None:
    cards, dev, controller = device
    surface = Surface(proc_asound_cards=cards, dev_snd=dev)
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    surface.open()

    os.write(controller, bytes([0x90, 0x12, 0x7F]))
    for _ in range(50):
        if events:
            break
        await asyncio.sleep(0.01)
    await surface.close()

    assert events == [protocol.ButtonPressed(2, Button.MUTE, True)]


async def test_a_missing_device_is_waited_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cards = tmp_path / "cards"
    cards.write_text("")
    surface = Surface(proc_asound_cards=cards, dev_snd=tmp_path)
    monkeypatch.setattr(surface_module, "SCAN_INTERVAL", 0.01)

    task = asyncio.create_task(surface.run())
    await asyncio.sleep(0.05)
    assert not surface.connected
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_the_device_is_connected_again_after_it_was_gone(
    device: tuple[Path, Path, int], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    cards, dev, _ = device
    surface = Surface(proc_asound_cards=cards, dev_snd=dev)
    monkeypatch.setattr(surface_module, "SCAN_INTERVAL", 0.01)
    connections: list[bool] = []
    surface.on_connection = connections.append
    caplog.set_level(logging.INFO)

    task = asyncio.create_task(surface.run())
    await asyncio.sleep(0.02)
    assert surface._midi is not None
    surface._midi.close()
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert connections[:3] == [True, False, True]
    assert "is gone" in caplog.text


async def test_a_reconnect_shows_everything_at_once_and_leaves_the_faders_where_they_are(
    device: tuple[Path, Path, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TIME_SCALE", 1.0)
    cards, dev, controller = device
    surface = Surface(proc_asound_cards=cards, dev_snd=dev)
    surface.startup = Pace("sweep", delay=0.02)
    for strip in surface.strips:
        strip.set_text(0, f"S{strip.index}")
        strip.set_color(Color.GREEN)
        strip.set_fader(0.5)
    assert surface.connect()
    await surface.settled()
    midi = surface._midi
    await surface.close()
    if surface._midi is midi:
        surface._on_closed()
    read_all(controller)

    # the USB cable was pulled and plugged in again
    assert surface.connect()
    surface.startup = Pace("sweep", delay=1.0)
    # long before a sweep would reach the last strip
    await asyncio.sleep(0.05)
    at_once = read_all(controller)
    await surface.settled()
    await surface.close()
    later = read_all(controller)

    # no startup sequence: every strip shows at once, none goes dark first
    assert protocol.lcd_colors([Color.BLACK] * 8) not in at_once
    assert all(protocol.lcd_text(index, 0, f"S{index}") in at_once for index in range(protocol.STRIPS))
    # the faders don't come up from the bottom: each gets its target again, for a device switched off meanwhile
    target = protocol.fader_value(0.5)
    sent = [message for message in protocol.MessageParser().feed(at_once + later) if message[0] & 0xF0 == 0xE0]
    assert all(message == protocol.fader(message[0] & 0x0F, target) for message in sent)
    assert {message[0] & 0x0F for message in sent} == set(range(protocol.STRIPS))


async def test_a_fader_that_is_put_away_goes_down_slowly(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(strip_module, "FADER_SLOW_SMOOTH_TIME", 0.2)
    # after a fast move the motor stops short of the bottom, a slow one gets there
    for strip in surface.strips[:2]:
        strip.set_fader(1.0)
    await surface.settled()
    surface.sent.clear()

    surface.strips[0].set_fader(0.0)
    surface.strips[1].reset()
    await surface.settled()

    fast, slow = surface.faders(0), surface.faders(1)
    assert fast[-1] == slow[-1] == 0
    assert len(slow) > 1.5 * len(fast)


async def test_the_faders_glide_as_fast_as_the_configuration_says(surface: RecordingSurface) -> None:
    for strip in surface.strips[:2]:
        strip.set_fader(0.0)
    await surface.settled()

    async def glide(motion: FaderMotion | None, slow: bool) -> int:
        """The steps the motor gets for a move to the top (or put away), with `motion`."""
        surface.motion = motion
        surface.sent.clear()
        if slow:
            surface.strips[1].set_fader(1.0)
            await surface.settled()
            surface.sent.clear()
            surface.strips[1].park()
        else:
            surface.strips[0].set_fader(1.0 if surface.strips[0].fader == 0 else 0.0)
        await surface.settled()
        return len(surface.faders(1 if slow else 0))

    built_in = await glide(None, slow=False)
    assert (
        await glide(FaderMotion(0.1, 0.3, bottom_clearance=0.0), slow=False) == built_in
    )  # the defaults are the built-in times
    assert await glide(FaderMotion(0.4, 0.3, bottom_clearance=0.0), slow=False) > 2 * built_in
    assert await glide(FaderMotion(0.1, 1.0, bottom_clearance=0.0), slow=True) > 2 * await glide(
        FaderMotion(0.1, 0.3, bottom_clearance=0.0), slow=True
    )


async def test_after_a_connect_the_strips_light_up_one_after_the_other(
    device: tuple[Path, Path, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TIME_SCALE", 1.0)
    cards, dev, controller = device
    surface = Surface(proc_asound_cards=cards, dev_snd=dev)
    surface.startup = Pace("sweep", delay=0.02)
    for strip in surface.strips:
        strip.set_text(0, f"S{strip.index}")
        strip.set_color(Color.GREEN)
    assert surface.connect()

    await asyncio.sleep(0.03)
    early = read_all(controller)
    # moves without a touch are reported (see `touchless_faders`), then at first dark, then strip 1 (and maybe 2), not
    # yet the others
    assert early.startswith(protocol.touchless_movable_faders(True) + protocol.lcd_colors([Color.BLACK] * 8))
    assert protocol.lcd_text(0, 0, "S0") in early
    assert protocol.lcd_text(7, 0, "S7") not in early
    # what a strip shows before its turn waits for it
    surface.strips[7].set_text(1, "later")
    surface.strips[7].set_meter(5)
    assert protocol.lcd_text(7, 1, "later") not in read_all(controller)

    await surface.settled()
    await surface.close()
    late = read_all(controller)
    assert protocol.lcd_text(7, 0, "S7") in late
    assert protocol.lcd_text(7, 1, "later") in late
    assert late.endswith(protocol.lcd_colors([Color.GREEN] * 8)) or protocol.lcd_colors([Color.GREEN] * 8) in late


async def test_a_fader_waits_for_its_turn_and_then_comes_up_slowly(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(strip_module, "FADER_SLOW_SMOOTH_TIME", 0.2)
    fast, slow = surface.strips[0], surface.strips[1]
    fast.set_fader(0.0)
    await surface.settled()
    assert not fast._slow
    surface.sent.clear()
    slow.shown = False

    fast.set_fader(1.0)
    slow.set_fader(1.0)
    await surface.settled()
    assert surface.faders(1) == []

    slow.reveal()
    await surface.settled()
    # its position is not known after a connect: it comes from the bottom, slowly
    assert surface.faders(1)[0] < protocol.fader_value(0.05)
    assert len(surface.faders(1)) > 1.5 * len(surface.faders(0))


async def test_after_a_reconnect_a_fader_comes_up_from_the_bottom_again(surface: RecordingSurface) -> None:
    strip = surface.strips[0]
    strip.set_fader(0.5)
    await surface.settled()
    surface.sent.clear()

    # switched off and on again: the device put its faders down meanwhile, without telling
    strip.connected()
    strip.reveal()
    await surface.settled()

    assert surface.faders(0)[0] < protocol.fader_value(0.05)
    assert surface.faders(0)[-1] == protocol.fader_value(0.5)


async def test_a_hand_on_the_fader_ends_a_slow_move(surface: RecordingSurface) -> None:
    strip = surface.strips[0]
    strip.park()
    surface._on_data(bytes([0x90, 0x68, 0x7F, 0xE0, 0x00, 0x40, 0x90, 0x68, 0x00]))

    assert not strip._slow


async def test_the_shutdown_sequence_goes_from_the_right(surface: RecordingSurface) -> None:
    for strip in surface.strips:
        strip.set_text(0, f"S{strip.index}")
    surface.sent.clear()

    await surface.put_away()

    blanks = [m for m in surface.sent if m.startswith(protocol.SYSEX_HEADER + b"\x12") and m[6] < 0x38]
    assert [m[6] // 7 for m in blanks] == list(reversed(range(8)))
    assert all(strip.text == ["", ""] for strip in surface.strips)


def texts_in_order(surface: RecordingSurface, line: int = 0) -> list[int]:
    """The strips whose first line was sent, in the order they were."""
    prefix = protocol.SYSEX_HEADER + b"\x12"
    return [m[6] // 7 for m in surface.sent if m.startswith(prefix) and m[6] < 0x38 and m[6] % 7 == 0]


def hide(surface: RecordingSurface) -> None:
    """Like a connect: the strips wait for their turn in the startup sequence."""
    for strip in surface.strips:
        strip.set_text(0, f"S{strip.index}")
        strip.set_color(Color.GREEN)
        strip.shown = False
    surface.sent.clear()


async def test_a_curtain_opens_from_the_middle_and_closes_from_the_outside(surface: RecordingSurface) -> None:
    surface.startup = surface.shutdown = Pace("curtain")
    hide(surface)
    await surface._reveal()
    assert texts_in_order(surface) == [3, 4, 2, 5, 1, 6, 0, 7]

    surface.sent.clear()
    await surface.put_away()
    assert texts_in_order(surface) == [0, 7, 1, 6, 2, 5, 3, 4]


async def test_instant_sequences_take_all_strips_at_once(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a stagger would show
    monkeypatch.setattr(surface_module, "TIME_SCALE", 1.0)
    surface.startup = surface.shutdown = Pace("instant", delay=10.0)
    hide(surface)
    await asyncio.wait_for(surface._reveal(), 1)
    assert texts_in_order(surface) == list(range(8))
    await asyncio.wait_for(surface.put_away(), 1)
    assert all(strip.text == ["", ""] for strip in surface.strips)


def lights(surface: RecordingSurface, index: int) -> list[tuple[str, int]]:
    """What the show sent to the ring, the meter and the buttons of a strip, in order: ("ring", 0x40 | position), ..."""
    result: list[tuple[str, int]] = []
    for message in surface.sent:
        if message[:2] == bytes([0xB0, protocol.V_POT_RING_CC + index]):
            # the center bit and the position
            result.append(("ring", message[2] & 0x4F))
        elif message[0] == 0xD0 and message[1] >> 4 == index:
            result.append(("meter", message[1] & 0x0F))
        elif message[0] == 0x90 and message[1] - index in Button.__members__.values() and message[1] < 0x20:
            result.append((Button(message[1] - index).name.lower(), message[2]))
    return result


SHOW = Pace("show", delay=0.06, step=0.03, fader=0.6)
"""The wave of `show` at its default pace."""


WAVE = [
    # up: the ring fills LED by LED, then the LEDs at its ends; the meter goes up; the buttons light from the top
    *(
        part
        for level in range(1, 13)
        for part in (
            ("ring", 0x40 | 11 if level == 12 else level),
            ("meter", round(14 * level / 12)),
            *((name, 0x7F) for number, name in enumerate(["rec", "solo", "mute", "select"]) if level == 3 * number + 1),
        )
    ),
    # down: the ring drains, the meter goes down, the buttons go off from the top
    *(
        part
        for down in range(1, 13)
        for part in (
            ("ring", 12 - down),
            ("meter", round(14 * (12 - down) / 12)),
            *((name, 0x00) for number, name in enumerate(["rec", "solo", "mute", "select"]) if down == 3 * number + 1),
        )
    ),
]
"""The light of a strip in the wave of `show`."""


async def test_the_show_sends_a_wave_of_light_and_faders_before_the_strips_show_what_they_are(
    surface: RecordingSurface,
) -> None:
    surface.startup = SHOW
    hide(surface)
    surface.strips[0].set_fader(0.5)
    surface.strips[1].set_fader(0.9)
    surface.sent.clear()

    await surface._reveal()
    await surface.settled()

    sent = surface.sent
    first_text = sent.index(protocol.lcd_text(0, 0, "S0"))
    assert protocol.lcd_colors([Color.WHITE] * 8) in sent[:first_text]
    for index in range(8):
        # the light goes up and down again, then the strip shows its own LEDs
        assert lights(surface, index)[: len(WAVE)] == WAVE
        assert sent.index(protocol.lcd_text(index, 0, f"S{index}")) > sent.index(protocol.ring(index, 0, RingMode.WRAP))
    # the faders rise and fall with the light: to the peak and down to their value, the bottom without one
    peak = protocol.fader_value(SHOW.fader)
    for index, value in [(0, protocol.fader_value(0.5)), (2, 0)]:
        faders = surface.faders(index)
        top = faders.index(max(faders))
        assert faders[top] == peak
        assert faders[: top + 1] == sorted(faders[: top + 1])
        assert faders[top:] == sorted(faders[top:], reverse=True)
        assert faders[-1] == value
    # a value above the peak: up to it and no further
    assert max(surface.faders(1)) == surface.faders(1)[-1] == protocol.fader_value(0.9)
    colors = [m for m in sent if m.startswith(protocol.SYSEX_HEADER + b"\x72")]
    assert colors[-1] == protocol.lcd_colors([Color.GREEN] * 8)
    assert texts_in_order(surface) == list(range(8))
    assert not surface._lit
    assert [strip.position for strip in surface.strips[:3]] == [protocol.fader_value(0.5), protocol.fader_value(0.9), 0]


async def test_the_show_at_the_end_runs_the_wave_from_the_right_and_leaves_the_strips_dark(
    surface: RecordingSurface,
) -> None:
    surface.shutdown = SHOW
    for strip in surface.strips:
        strip.set_color(Color.BLUE)
        strip.set_led(Button.SELECT, Led.ON)
        strip.set_fader(1.0)
    surface.strips[0].set_color(Color.BLACK)
    surface.strips[1].set_fader(0.2)
    await surface.settled()
    surface.sent.clear()

    await surface.put_away()

    assert lights(surface, 7)[: len(WAVE)] == WAVE
    assert protocol.lcd_colors([Color.BLACK, *[Color.BLUE] * 6, Color.WHITE]) in surface.sent
    # down from the top; up to the peak and down from a value below it
    assert surface.faders(7) == sorted(surface.faders(7), reverse=True)
    assert max(surface.faders(1)) == protocol.fader_value(SHOW.fader)
    rings = [surface.sent.index(protocol.ring(index, 1, RingMode.WRAP)) for index in range(8)]
    assert rings == sorted(rings, reverse=True)
    assert all(strip.color == Color.BLACK and strip.position == 0 for strip in surface.strips)
    assert all(strip.leds[Button.SELECT] == Led.OFF for strip in surface.strips)
    assert all(surface.faders(index)[-1] == 0 for index in range(8))
    colors = [m for m in surface.sent if m.startswith(protocol.SYSEX_HEADER + b"\x72")]
    assert colors[-1] == protocol.lcd_colors([Color.BLACK] * 8)
    assert not surface._lit


async def test_a_finger_on_a_fader_keeps_it_out_of_the_wave(surface: RecordingSurface) -> None:
    surface.shutdown = SHOW
    strip = surface.strips[3]
    strip.set_fader(0.4)
    await surface.settled()
    strip.touched = True
    surface.sent.clear()

    await surface.put_away()

    # the light still goes up and down; the motor waits for the finger to let go
    assert lights(surface, 3)[: len(WAVE)] == WAVE
    assert surface.faders(3) == []


async def test_a_device_that_goes_away_ends_the_startup_sequence(
    device: tuple[Path, Path, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TIME_SCALE", 1.0)
    cards, dev, _ = device
    surface = Surface(proc_asound_cards=cards, dev_snd=dev)
    surface.startup = Pace("sweep", delay=1.0)
    assert surface.connect()
    revealer = surface._revealer
    assert revealer is not None
    await asyncio.sleep(0)

    assert surface._midi is not None
    surface._midi.close()
    await asyncio.sleep(0)

    assert revealer.cancelled() or revealer.done()
    assert not surface.strips[7].shown


async def test_a_fader_the_device_moves_by_itself_goes_back_to_its_value(surface: RecordingSurface) -> None:
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    strip = surface.strips[0]
    strip.set_fader(0.5)
    await surface.settled()

    # after it was switched on, the device moves its faders down: without a touch, no hand did that
    surface._on_data(bytes([0xE0, 0x00, 0x00]))
    await asyncio.sleep(0.01)
    await surface.settled()

    assert events == []
    assert surface.faders(0)[-1] == protocol.fader_value(0.5)
    assert strip.position == protocol.fader_value(0.5)


async def test_a_touch_that_comes_late_makes_the_moves_before_it_count(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TOUCH_GRACE", 10.0)
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    strip = surface.strips[0]
    strip.set_fader(0.5)
    await surface.settled()
    surface.sent.clear()

    # a quick hand: the device reports the touch after the first moves
    surface._on_data(bytes([0xE0, 0x00, 0x30, 0xE0, 0x00, 0x20]))
    strip.set_fader(0.6)
    await asyncio.sleep(0.05)
    # the motor kept still meanwhile
    assert surface.faders(0) == []
    assert events == []

    surface._on_data(bytes([0x90, 0x68, 0x7F]))
    assert events == [protocol.FaderTouched(0, True), protocol.FaderMoved(0, 0x1000)]
    assert not strip.held


async def test_a_disconnect_forgets_moves_without_a_touch(
    device: tuple[Path, Path, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TOUCH_GRACE", 10.0)
    cards, dev, controller = device
    surface = Surface(proc_asound_cards=cards, dev_snd=dev)
    assert surface.connect()
    os.write(controller, bytes([0xE0, 0x00, 0x30]))
    for _ in range(50):
        if surface.strips[0].held:
            break
        await asyncio.sleep(0.01)
    assert surface.strips[0].held

    assert surface._midi is not None
    surface._midi.close()
    await asyncio.sleep(0)

    assert not surface.strips[0].held
    assert surface._unconfirmed == {}


@pytest.fixture
def touchless(surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch) -> list[protocol.StripEvent]:
    """Fader 1 has no working touch sensor; the events of the surface."""
    monkeypatch.setattr(surface_module, "TOUCHLESS_LET_GO", 0.05)
    surface.touchless = frozenset({0})
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    return events


async def test_a_move_of_a_touchless_fader_is_a_touch(
    surface: RecordingSurface, touchless: list[protocol.StripEvent]
) -> None:
    strip = surface.strips[0]
    strip.set_fader(0.5)
    await surface.settled()
    surface.sent.clear()

    surface._on_data(bytes([0xE0, 0x00, 0x30]))
    await asyncio.sleep(0.03)
    surface._on_data(bytes([0xE0, 0x00, 0x20]))
    # the volume follows the hand (rounded): the target moves, the motor keeps still
    strip.set_fader(0.3)
    await asyncio.sleep(0.03)
    assert touchless == [
        protocol.FaderTouched(0, True),
        protocol.FaderMoved(0, 0x1800),
        protocol.FaderMoved(0, 0x1000),
    ]
    assert strip.touched
    assert surface.faders(0) == []

    # a pause: the finger is gone, and the fader goes to its target
    await asyncio.sleep(0.05)
    assert touchless[-1] == protocol.FaderTouched(0, False)
    assert not strip.touched
    await surface.settled()
    assert surface.faders(0)[-1] == protocol.fader_value(0.3)

    # the other faders still need a touch
    surface._on_data(bytes([0xE1, 0x00, 0x30]))
    assert len(touchless) == 4
    assert surface.strips[1].held


async def test_a_touchless_fader_stays_where_the_hand_left_it_near_its_target(
    surface: RecordingSurface, touchless: list[protocol.StripEvent]
) -> None:
    strip = surface.strips[0]
    strip.set_fader(0.5)
    await surface.settled()
    # no target again after it arrived: each one engages the motor, against a hand that grips the fader
    assert surface.faders(0)[-1] == protocol.fader_value(0.5)
    assert surface.faders(0).count(protocol.fader_value(0.5)) == 1
    surface.sent.clear()

    # pushed to the end stop; the top of the scale is a little below it
    surface._on_data(bytes([0xE0, 0x7F, 0x7F]))
    strip.set_fader(0.99)
    await asyncio.sleep(0.1)
    await surface.settled()
    # let go: the motor gets where the hand left it, once (else the device moves it back to its last target)
    assert surface.faders(0) == [protocol.FADER_MAX]
    # the same value once more keeps it there; a change elsewhere moves it
    strip.set_fader(0.99)
    await surface.settled()
    assert surface.faders(0) == [protocol.FADER_MAX]
    strip.set_fader(0.5)
    await surface.settled()
    assert surface.faders(0)[-1] == protocol.fader_value(0.5)


async def test_a_touchless_fader_takes_only_moves_as_a_touch_and_a_release_as_letting_go(
    surface: RecordingSurface, touchless: list[protocol.StripEvent]
) -> None:
    # a sensor stuck on: its touch alone holds nothing, the motor still follows the value
    surface._on_data(bytes([0x90, 0x68, 0x7F]))
    await asyncio.sleep(0.1)
    assert touchless == []
    assert not surface.strips[0].touched

    # a move is the touch; the touch of the sensor adds nothing, and half a second without a move lets go
    surface._on_data(bytes([0xE0, 0x00, 0x30]))
    surface._on_data(bytes([0x90, 0x68, 0x7F]))
    await asyncio.sleep(0.1)
    assert touchless == [
        protocol.FaderTouched(0, True),
        protocol.FaderMoved(0, 0x1800),
        protocol.FaderTouched(0, False),
    ]

    # a release of a sensor that works after all lets go at once, before the pause
    surface._on_data(bytes([0xE0, 0x00, 0x30, 0x90, 0x68, 0x00]))
    assert touchless[3:] == [
        protocol.FaderTouched(0, True),
        protocol.FaderMoved(0, 0x1800),
        protocol.FaderTouched(0, False),
    ]
    await asyncio.sleep(0.1)
    assert len(touchless) == 6


async def test_a_sensor_stuck_on_is_marked_and_lets_go_of_its_fader(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(surface_module, "STUCK_AFTER", 1.0)
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    strip = surface.strips[0]
    strip.set_fader(0.5)
    await surface.settled()

    # a touch that stays, without a move: a finger may rest there for a while
    surface._on_data(bytes([0x90, 0x68, 0x7F]))
    await asyncio.sleep(2.5)
    assert strip.touched
    # but not that long: the fader is marked, its motor follows the value again
    await asyncio.sleep(0.5)
    assert surface.touchless == {0}
    assert not strip.touched
    assert events == [protocol.FaderTouched(0, True), protocol.FaderTouched(0, False)]
    assert "Fader 1: its touch sensor fails" in caplog.text
    # the daemon sends the value again, but the device holds the motor of a touched fader still: the touch is stuck
    surface.sent.clear()
    strip.set_fader(0.3)
    await surface.settled()
    assert surface.faders(0)[-1] == protocol.fader_value(0.3)
    assert surface.stuck_touch == {0}
    assert caplog.text.count("its motor follows no value") == 1
    # still stuck after more of it: told once
    await asyncio.sleep(3.0)
    assert caplog.text.count("its motor follows no value") == 1

    # the sensor lets go: no longer stuck
    surface._on_data(bytes([0x90, 0x68, 0x00]))
    assert surface.stuck_touch == set()

    # set to work, it is trusted whatever the watch found
    surface.touch_faders = frozenset({0})
    assert surface.touchless == frozenset()
    assert surface.broken_touch == {0}


async def test_a_touchless_fader_whose_sensor_reports_the_touch_late_did_not_miss_it(
    surface: RecordingSurface, touchless: list[protocol.StripEvent], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TOUCH_GRACE", 0.3)
    surface.strips[0].set_fader(0.5)
    await surface.settled()
    for _ in range(3):
        # the move is the touch; the sensor reports it a little later, then the release
        surface._on_data(bytes([0xE0, 0x00, 0x30]))
        await asyncio.sleep(0.1)
        surface._on_data(bytes([0x90, 0x68, 0x7F]))
        surface._on_data(bytes([0x90, 0x68, 0x00]))
        await asyncio.sleep(2.0)
    record = surface.touch_watch.records[0]
    assert (record.missed, round(record.worked, 1)) == (0.0, 4.9)

    # without a touch of its sensor, it missed one
    surface._on_data(bytes([0xE0, 0x00, 0x10]))
    await asyncio.sleep(2.0)
    assert surface.touch_watch.records[0].missed == 1.0


async def test_moves_right_after_a_connect_are_the_device_s_own(
    device: tuple[Path, Path, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "TOUCH_GRACE", 10.0)
    monkeypatch.setattr(surface_module, "TOUCHLESS_LET_GO", 10.0)
    cards, dev, controller = device
    surface = Surface(proc_asound_cards=cards, dev_snd=dev)
    surface.touchless = frozenset({0})
    events: list[protocol.StripEvent] = []
    surface.on_event = events.append
    assert surface.connect()

    # after it was switched on, the device moves its faders down: they wait for a touch like the others
    os.write(controller, bytes([0xE0, 0x00, 0x30]))
    for _ in range(50):
        if surface.strips[0].held:
            break
        await asyncio.sleep(0.01)
    assert surface.strips[0].held
    assert events == []

    # later a move is a touch; a disconnect forgets it
    surface._connected_at -= surface_module.TOUCHLESS_STARTUP
    surface._on_data(bytes([0xE1, 0x00, 0x30, 0xE0, 0x00, 0x20]))
    assert surface._fingers.keys() == {0}
    assert surface._midi is not None
    surface._midi.close()
    await asyncio.sleep(0)
    assert surface._fingers == {}


async def test_a_banner_shows_across_the_lcds_and_goes(surface: RecordingSurface):
    surface.strips[3].set_text(0, "Speaker")
    surface.sent.clear()
    surface.banner("Gaming", "steam", 0.02)
    assert surface.strips[3].shown_text == ("    Gam", "    ste")
    assert surface.strips[4].shown_text == ("ing    ", "am     ")
    assert surface.strips[0].shown_text == (" " * 7, " " * 7)
    assert protocol.lcd_text(3, 0, "    Gam") in surface.sent
    # what the strips show meanwhile comes after the banner
    surface.strips[3].set_text(0, "Phones")
    assert protocol.lcd_text(3, 0, "Phones") not in surface.sent
    assert surface.strips[3].text == ["Phones", ""]
    # a connect shows the banner too
    assert protocol.lcd_text(3, 0, "    Gam") in surface.strips[3].connected()
    await asyncio.sleep(0.05)
    assert surface.strips[3].shown_text == ("Phones", "")
    assert protocol.lcd_text(3, 0, "Phones") in surface.sent


async def test_a_banner_shows_on_all_lcds_in_the_color_of_its_mode(surface: RecordingSurface) -> None:
    # also the dark ones, whose banner couldn't be read without their backlight
    surface.strips[1].set_color(Color.GREEN)
    surface.sent.clear()
    surface.banner("Gaming", "", 0.02, Color.MAGENTA)
    assert surface.sent[-1] == protocol.lcd_colors([Color.MAGENTA] * 8)
    await asyncio.sleep(0.05)
    assert surface.sent[-1] == protocol.lcd_colors([Color.BLACK, Color.GREEN, *[Color.BLACK] * 6])


async def test_a_flash_lights_a_dark_lcd_white_while_it_shows(surface: RecordingSurface) -> None:
    surface.strips[1].set_color(Color.GREEN)
    surface.sent.clear()
    surface.flash(0, "Mic", "call", 0.02)
    assert surface.sent[-1] == protocol.lcd_colors([Color.WHITE, Color.GREEN, *[Color.BLACK] * 6])
    await asyncio.sleep(0.05)
    assert surface.sent[-1] == protocol.lcd_colors([Color.BLACK, Color.GREEN, *[Color.BLACK] * 6])


async def test_a_virtual_strip_shows_on_the_strip_it_is_on(surface: RecordingSurface) -> None:
    strip = VirtualStrip(surface, 12)
    strip.set_text(0, "Spotify long")
    strip.set_led(Button.REC, Led.FLASH)
    strip.set_ring(3, RingMode.WRAP)
    strip.set_color(Color.GREEN)
    strip.set_meter(5)
    # on none: nothing goes to the device
    assert surface.sent == []
    assert strip.text[0] == "Spotify"

    target = surface.strips[2]
    strip.bind(target)
    assert (target.text[0], target.leds[Button.REC], target.ring, target.color) == (
        "Spotify",
        Led.FLASH,
        (3, RingMode.WRAP),
        Color.GREEN,
    )
    # a fader it never set goes down
    assert target.fader == 0
    strip.set_meter(7)
    assert surface.meters(2) == [7]
    strip.set_fader(0.5)
    assert target.fader == protocol.fader_value(0.5)

    strip.bind(None)
    strip.set_text(1, "50%")
    assert target.text[1] == ""


async def test_a_flash_shows_on_one_strip_for_a_while_and_gives_way_to_a_banner() -> None:
    surface = RecordingSurface()
    surface.strips[2].set_text(0, "Mic")
    surface.flash(2, "Mic", "call", 0.01)
    assert surface.strips[2].shown_text == ("  Mic  ", " call  ")  # an odd space goes right
    surface.flash(2, "Voice", "call", 0.01)
    assert surface.strips[2].shown_text == (" Voice ", " call  ")
    await asyncio.sleep(0.02)
    assert surface.strips[2].shown_text == ("Mic", "")
    surface.flash(1, "Game", "gaming", 10)
    surface.banner("Gaming", "", 10)
    banner = surface.strips[3].overlay
    surface.flash(3, "Out", "", 10)
    assert surface.strips[3].overlay == banner
    surface.end_banner()
    assert surface.strips[1].overlay is None


async def test_a_test_borrows_the_device_and_the_strips_show_again_after_it(surface: RecordingSurface) -> None:
    strip = surface.strips[0]
    strip.set_text(0, "Speaker")
    strip.set_color(Color.CYAN)
    surface.flash(0, "Boxes", "call", 5)

    (borrowed, *_) = surface.lend()

    # the flash ended with it; the test has the LCD, the strip keeps what is drawn on it
    assert surface.mirror.text(0)[0] == " " * protocol.LCD_CELL_WIDTH
    borrowed.set_text(0, "strip 1")
    strip.set_text(0, "Desk")
    surface.flash(0, "Boxes", "call", 5)
    surface.banner("gaming", "", 5)
    assert surface.mirror.text(0)[0] == "strip 1"
    assert surface.front[0] is borrowed

    surface.take_back()
    surface.take_back()

    assert surface.mirror.text(0)[0] == "Desk".ljust(protocol.LCD_CELL_WIDTH)
    assert surface.mirror.strips[0].color == Color.CYAN
    assert surface.front[0] is strip


async def test_the_motor_follows_a_fader_the_gui_holds(surface: RecordingSurface) -> None:
    strip = surface.strips[0]
    strip.set_fader(0.2)
    await surface.settled()
    surface.sent.clear()

    surface._handle(protocol.FaderTouched(0, True), played=True)
    surface._handle(protocol.FaderMoved(0, protocol.fader_value(0.6)), played=True)
    # the value that lags behind the hand doesn't pull the fader back
    strip.set_fader(0.3)
    await surface.settled()
    assert surface.faders(0)[-1] == protocol.fader_value(0.6)
    assert not strip.touched


async def test_the_live_view_hears_of_a_glide_but_not_of_each_tick(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    surface.strips[0].set_fader(0.0)
    await surface.settled()
    told: list[tuple[StripState, ...]] = []

    def shown() -> tuple[StripState, ...]:
        return strip_states(surface, surface.now())

    send = surface.send

    def checked(message: bytes, tell: bool = True) -> None:
        send(message, tell)
        if not tell:
            # a tick it doesn't hear of changes nothing the GUI can't draw by itself
            assert shown() == told[-1]

    monkeypatch.setattr(surface, "send", checked)
    surface.on_change = lambda: told.append(shown())
    surface.sent.clear()

    surface.strips[0].set_fader(1.0)
    await surface.settled()

    assert len(surface.faders(0)) > 20
    # the first tick and the arrival; the target sent again after it (FADER_CONFIRM_DELAYS) repeats what it knows
    assert len(told) == 2
    assert told[0][0].glide is not None
    assert told[-1] == shown()
    assert told[-1][0].fader == 1.0


class Glider:
    """Drives the glide of strip 0 by hand, at the times a test picks, and counts what the live view hears of."""

    def __init__(self, surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch) -> None:
        self.surface, self.strip = surface, surface.strips[0]
        monkeypatch.setattr(surface, "glide", lambda strip: None)
        self.told = 0
        surface.on_change = self.count
        # known, at the bottom, at rest
        self.strip.set_fader(0.0)
        self.strip.moved_by_hand(protocol.fader_value(0.0))
        surface.send(protocol.fader(0, protocol.fader_value(0.0)))
        self.told = 0

    def count(self) -> None:
        self.told += 1

    def told_glide(self) -> tuple[float, float, int, float, float, float, float | None]:
        glide = self.strip.glide
        assert glide is not None
        return glide


def test_a_late_tick_catches_up_with_where_the_gui_draws_the_fader(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    glider = Glider(surface, monkeypatch)
    glider.strip.set_fader(1.0)
    glider.strip.step(10.0)
    position, velocity, target, smooth, ease, ramp, _at = glider.told_glide()

    # the event loop was busy: the ticks come late, the fader is where the GUI draws it all the same
    for late in (10.0351, 10.0512, 10.0899):
        glider.strip.step(late)
        assert surface.faders(0)[-1] == round(glided(position, velocity, target, smooth, late - 10.0, ease, ramp))
    assert glider.told == 1


def test_the_live_view_hears_of_a_glide_that_changes_its_course_or_starts_over(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    glider = Glider(surface, monkeypatch)
    glider.strip.set_fader(1.0)
    glider.strip.step(10.0)
    glider.strip.step(10.01)
    assert glider.told == 1
    first = glider.told_glide()

    # slower, toward the same target
    surface.motion = FaderMotion(0.3, 0.6)
    glider.strip.step(10.02)
    assert glider.told == 2
    slower = glider.told_glide()
    assert slower[3] == 0.3
    glider.strip.step(10.03)
    assert glider.told == 2

    # from elsewhere (a hand, the wave of `show`), toward the same target: the GUI draws it from there
    glider.strip.moved_by_hand(4000)
    glider.strip.step(10.04)
    assert glider.told == 3
    again = glider.told_glide()
    assert again[0] != slower[0]
    assert again != first
