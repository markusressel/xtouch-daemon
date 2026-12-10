"""
A strip of the device: what it shows, and the motor of its fader.
"""

import asyncio

import pytest

from tests.support.hardware import RecordingSurface
from xtouch_daemon.config.values import FaderMotion
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware import strip as strip_module
from xtouch_daemon.hardware.protocol import Button, Color, Led, RingMode
from xtouch_daemon.hardware.strip import Strip, VirtualStrip


def test_unchanged_leds_texts_rings_and_colors_are_not_sent_again(surface: RecordingSurface) -> None:
    strip = surface.strips[0]

    for _ in range(2):
        strip.set_led(Button.MUTE, Led.ON)
        strip.set_text(1, "50%")
        strip.set_ring(3, RingMode.WRAP)
        strip.set_color(Color.RED)

    assert surface.sent == [
        protocol.led(0, Button.MUTE, Led.ON),
        protocol.lcd_text(0, 1, "50%"),
        protocol.ring(0, 3, RingMode.WRAP),
        protocol.lcd_colors([Color.RED, *[Color.BLACK] * 7]),
    ]


def test_each_line_of_the_lcd_puts_its_text_where_it_is_aligned(surface: RecordingSurface) -> None:
    strip = surface.strips[0]
    strip.set_text(0, "Out")
    strip.set_text(1, "50%")
    surface.sent.clear()

    surface.align_lcds(("center", "left"))
    strip.set_text(0, "Phones")

    assert surface.sent == [
        protocol.lcd_text(0, 0, "  Out  "),
        protocol.lcd_text(0, 1, "50%"),
        protocol.lcd_text(0, 0, "Phones "),
    ]


async def test_a_reset_strip_is_dark_and_its_fader_goes_down(surface: RecordingSurface) -> None:
    strip = surface.strips[1]
    strip.set_color(Color.GREEN)
    strip.set_text(0, "Buds")
    strip.set_led(Button.SELECT, Led.ON)
    strip.set_fader(0.5)
    await surface.settled()

    strip.reset()
    await surface.settled()

    assert strip.color == Color.BLACK
    assert strip.text == ["", ""]
    assert strip.leds[Button.SELECT] == Led.OFF
    assert strip.ring == (0, RingMode.DOT)
    assert surface.faders(1)[-1] == 0


async def test_a_touched_fader_moves_only_when_it_is_let_go(surface: RecordingSurface) -> None:
    strip = surface.strips[0]

    surface._on_data(bytes([0x90, 0x68, 0x7F]))
    strip.set_fader(0.5)
    await surface.settled()
    assert surface.faders(0) == []

    surface._on_data(bytes([0x90, 0x68, 0x00]))
    await surface.settled()
    assert surface.faders(0)[-1] == protocol.fader_value(0.5)


async def test_a_fader_let_go_at_its_target_gets_it_again(surface: RecordingSurface) -> None:
    strip = surface.strips[0]
    strip.set_fader(1.0)
    await surface.settled()
    surface.sent.clear()

    # moved to the bottom by hand, and the handler follows it there: the device would move the fader back to the
    # top, the value it got last, unless it gets the bottom
    surface._on_data(bytes([0x90, 0x68, 0x7F, 0xE0, 0x00, 0x00]))
    strip.set_fader(0.0)
    surface._on_data(bytes([0x90, 0x68, 0x00]))
    await surface.settled()

    assert surface.faders(0) == [0, 0, 0]


async def test_a_fader_glides_from_where_the_hand_left_it(surface: RecordingSurface) -> None:
    strip = surface.strips[0]
    strip.set_fader(0.0)
    await surface.settled()
    surface.sent.clear()

    # moved to the top by hand, then the fader should be at 0
    surface._on_data(bytes([0x90, 0x68, 0x7F, 0xE0, 0x7F, 0x7F, 0x90, 0x68, 0x00]))
    strip.set_fader(0.0)
    await surface.settled()

    values = surface.faders(0)
    assert len(values) > 5
    assert values == sorted(values, reverse=True)
    assert values[0] < protocol.FADER_MAX
    assert values[-1] == 0


async def arrival(strip: Strip) -> None:
    for _ in range(1000):
        if strip._position == strip.fader and strip._velocity == 0.0:
            return
        await asyncio.sleep(0.001)
    raise AssertionError("the fader never arrived")


async def test_an_arrived_fader_gets_its_target_again_later(
    surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(strip_module, "FADER_CONFIRM_DELAYS", (0.02, 0.05))
    strip = surface.strips[0]
    loop = asyncio.get_running_loop()
    strip.set_fader(0.5)
    await arrival(strip)
    arrived = loop.time()
    count = len(surface.faders(0))

    await surface.settled()

    # the motor of the device may have stopped short of it: the target again, twice
    assert surface.faders(0)[count:] == [protocol.fader_value(0.5)] * 2
    # after the last delay, at the next tick (`arrival()` sees the arrival up to a millisecond late)
    assert 0.05 - 0.001 <= loop.time() - arrived <= 0.05 + strip_module.FADER_TICK + 0.001


async def test_a_virtual_strip_leaves_the_parts_a_claim_shows_alone() -> None:
    surface = RecordingSurface()
    device = surface.strips[0]
    view = VirtualStrip(surface, 9)
    view.set_led(Button.SELECT, Led.ON)
    view.set_led(Button.MUTE, Led.ON)
    view.set_ring(5, RingMode.WRAP)
    view.set_fader(0.5)
    view.mask(frozenset({"select", "encoder", "fader"}))
    device.set_ring(2)
    view.bind(device)
    assert device.leds[Button.SELECT] == Led.OFF
    assert device.leds[Button.MUTE] == Led.ON
    assert device.ring == (2, RingMode.DOT)
    assert device.fader is None
    view.set_led(Button.SELECT, Led.FLASH)
    view.set_ring(7, RingMode.WRAP)
    view.set_fader(0.75)
    assert device.leds[Button.SELECT] == Led.OFF
    assert device.ring == (2, RingMode.DOT)
    # the claim gives the parts back: they show what the strip shows
    view.mask(frozenset({"select"}))
    assert device.ring == (7, RingMode.WRAP)
    assert device.fader == protocol.fader_value(0.75)
    assert device.leds[Button.SELECT] == Led.OFF
    view.mask(frozenset())
    assert device.leds[Button.SELECT] == Led.FLASH
    # off the device: nothing to give back
    view.bind(None)
    view.mask(frozenset({"fader"}))
    view.mask(frozenset())


async def test_a_virtual_strip_leaves_the_color_the_second_line_and_the_meter_to_a_claim() -> None:
    surface = RecordingSurface()
    device = surface.strips[0]
    view = VirtualStrip(surface, 9)
    view.set_color(Color.RED)
    view.set_text(0, "Speaker")
    view.set_text(1, "50%")
    view.mask(frozenset({"color", "lcd", "meter"}))
    view.bind(device)
    assert (device.color, device.text) == (Color.BLACK, ["Speaker", ""])
    view.set_color(Color.BLUE)
    view.set_text(0, "Phones")
    view.set_text(1, "60%")
    view.set_meter(5)
    assert (device.color, device.text) == (Color.BLACK, ["Phones", ""])
    assert surface.meters(0) == []
    # given back: they show what the strip shows
    view.mask(frozenset())
    assert (device.color, device.text) == (Color.BLUE, ["Phones", "60%"])
    view.set_meter(5)
    assert surface.meters(0) == [5]


async def test_a_strip_tells_what_its_controls_do_and_the_claims_win() -> None:
    surface = RecordingSurface()
    changes: list[None] = []
    surface.on_change = lambda: changes.append(None)
    device = surface.strips[0]
    view = VirtualStrip(surface, 9)
    view.set_controls({"fader": "The volume of Spotify.", "mute": "Mutes Spotify."})
    assert device.controls == {}
    # on the strip of the device it shows there, and again only when it changed
    view.bind(device)
    assert device.controls == view.controls == {"fader": "The volume of Spotify.", "mute": "Mutes Spotify."}
    changes.clear()
    view.set_controls({"fader": "The volume of Spotify.", "mute": "Mutes Spotify."})
    assert changes == []
    view.set_controls({"fader": "The volume of Spotify."})
    assert changes == [None]
    # the controls of the slot say what the parts they take do
    device.set_claimed({"fader": "Sets a value.", "select": "Toggles night."})
    assert device.controls == {"fader": "Sets a value.", "select": "Toggles night."}
    device.set_claimed({})
    assert device.controls == {"fader": "The volume of Spotify."}
    # a strip that is reset says nothing
    device.reset()
    assert device.controls == {}


def test_a_fader_comes_up_to_speed_when_it_starts_and_when_it_turns_around() -> None:
    target, smooth, ease = 8000.0, 0.1, 0.05
    kick = strip_module.glide_step(0.0, 0.0, target, smooth)[0]
    soft = strip_module.glide_step(0.0, 0.0, target, smooth, ease, 0.0)[0]
    assert 0 < soft < kick / 5

    # up for a while, at full speed, then back down: the turn starts softly again
    position, velocity, ramp = 0.0, 0.0, 0.0
    for _ in range(10):
        position, velocity, ramp, _ = strip_module.glide_step(position, velocity, target, smooth, ease, ramp)
    assert ramp == 1.0
    # the spring brakes first, with its speed; where it turns, it comes up to speed again
    ramps = []
    for _ in range(30):
        position, velocity, ramp, _ = strip_module.glide_step(position, velocity, 0.0, smooth, ease, ramp)
        ramps.append(ramp)
    assert min(ramps) < 0.5


def test_a_fader_keeps_clear_of_its_end_stops_and_reads_0_and_1_beyond() -> None:
    motion = FaderMotion(0.1, 0.3, bottom_clearance=0.02, top_clearance=0.03)
    bottom = protocol.fader_value(0.02)
    top = protocol.FADER_MAX - protocol.fader_value(0.03)
    assert strip_module.to_device(0.0, motion) == bottom
    assert strip_module.to_device(1.0, motion) == top
    assert strip_module.from_device(0, motion) == 0.0
    assert strip_module.from_device(bottom, motion) == 0.0
    # pushed against the top end stop by hand: the top
    assert strip_module.from_device(protocol.FADER_MAX, motion) == 1.0
    for fraction in (0.25, 0.5, 0.77):
        assert strip_module.from_device(strip_module.to_device(fraction, motion), motion) == pytest.approx(
            fraction, abs=0.001
        )


@pytest.mark.parametrize("top", [False, True])
async def test_a_fader_left_beyond_a_clearance_by_hand_stays_there(surface: RecordingSurface, top: bool) -> None:
    surface.motion = FaderMotion(0.1, 0.3, bottom_clearance=0.02, top_clearance=0.02)
    end, near, nearer = (1.0, protocol.FADER_MAX - 40, protocol.FADER_MAX - 20) if top else (0.0, 40, 20)
    strip = surface.strips[0]
    strip.set_fader(0.5)
    await surface.settled()

    strip.moved_by_hand(near)
    strip.set_fader(end)
    await surface.settled()
    assert strip.fader == near
    # already at its end: the value doesn't change, the release keeps it where the hand left it
    strip.set_fader(end)
    await surface.settled()
    strip.touch(True)
    strip.moved_by_hand(nearer)
    strip.touch(False)
    await surface.settled()
    assert strip.fader == nearer
    assert surface.faders(0)[-1] == nearer
    strip.set_fader(0.5)
    await surface.settled()
    assert strip.fader == strip_module.to_device(0.5, surface.motion)
