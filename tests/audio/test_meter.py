import array
import asyncio
import stat
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.support.processes import child_processes
from xtouch_daemon.audio import meter as meter_module
from xtouch_daemon.audio.meter import (
    CHUNK_BYTES,
    CLIP_HOLD,
    DIP_HOLD,
    OWN_LATENCY,
    CaptureTarget,
    Meter,
    capture,
    capture_command,
    level_of,
    scale_of,
)
from xtouch_daemon.hardware.protocol import METER_MAX, METER_SIGNAL_MAX

OUTPUT = CaptureTarget(node=None, monitor=True)
STREAM = CaptureTarget(node="42", monitor=False)
INPUT = CaptureTarget(node="mic", monitor=False)

# real pw-record stand-ins: their output comes in real time
pytestmark = pytest.mark.looptime(False)


def samples(*values: float) -> bytes:
    return array.array("f", values).tobytes()


def test_the_level_spreads_the_decibels_over_the_leds():
    assert level_of(0.0) == 0
    assert level_of(-1.0) == 0
    # full scale and above clips: the red LED
    assert level_of(1.0) == METER_MAX
    assert level_of(2.0) == METER_MAX
    assert level_of(0.999) == METER_SIGNAL_MAX
    # -60 dB and below is the floor
    assert level_of(0.0001) == 0
    assert level_of(0.001) == 0
    # -6 dB is the 11th of 12 LEDs, -30 dB the 6th
    assert level_of(0.5) == 11
    assert level_of(10 ** (-30 / 20)) == 6


def executable(directory: Path, script: str) -> str:
    path = directory / "pw-record"
    path.write_text("#!/bin/sh\n" + script)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def chunk_of(value: float) -> str:
    """A shell command that writes one chunk of samples of `value`."""
    data = samples(*[value] * (CHUNK_BYTES // 4))
    return "printf '" + "".join(f"\\{byte:03o}" for byte in data) + "'\n"


async def test_a_silent_capture_is_restarted_only_while_its_target_plays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.setattr(meter_module, "STALL_TIMEOUT", 0.05)
    caplog.set_level("INFO")
    command = executable(tmp_path, "exec sleep 10\n")
    answers = iter([False, False, True])
    asked: list[bool] = []

    def playing() -> bool:
        asked.append(next(answers))
        return asked[-1]

    await asyncio.wait_for(capture(OUTPUT, lambda peak: None, playing, command), 5)
    assert asked == [False, False, True]
    assert "the default output gets no audio" in caplog.text


async def wait_for(condition: Callable[[], bool]) -> None:
    for _ in range(1000):
        if condition():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("the condition did not come true")


def test_a_clip_lights_the_red_led_for_a_while():
    now = 100.0
    meter = Meter(lambda target: False, clock=lambda: now)
    meter.feed(0.5)
    meter.feed(1.0)
    meter.feed(0.25)
    assert meter.take_level() == METER_MAX
    # also without audio, and with quieter audio
    now += CLIP_HOLD / 2
    assert meter.take_level() == METER_MAX
    meter.feed(0.5)
    assert meter.take_level() == METER_MAX
    now += CLIP_HOLD / 2
    meter.feed(0.5)
    assert meter.take_level() == 11
    assert meter.take_level() is None


def test_a_meter_shows_a_dip_by_one_led_only_when_it_lasts():
    now = 100.0
    meter = Meter(lambda target: False, clock=lambda: now)
    meter.feed(0.5)
    assert meter.take_level() == 11
    # one LED lower for a moment: no flicker
    now += 0.025
    meter.feed(0.3)
    assert meter.take_level() == 11
    meter.feed(0.5)
    assert meter.take_level() == 11
    # one LED lower for DIP_HOLD: shown
    levels = []
    for _ in range(3):
        meter.feed(0.3)
        levels.append(meter.take_level())
        now += DIP_HOLD / 2
    assert levels == [11, 11, 10]
    # a pause in the music shows at once, a rise too
    meter.feed(0.001)
    assert meter.take_level() == 0
    meter.feed(0.5)
    assert meter.take_level() == 11
    # a longer hold (`meter_dip_hold`): the same dip waits longer
    meter.smooth("dips", 20.0, 0.1)
    meter.feed(0.5)
    assert meter.take_level() == 11
    levels = []
    for _ in range(5):
        meter.feed(0.3)
        levels.append(meter.take_level())
        now += 0.025
    assert levels == [11, 11, 11, 11, 10]


def test_a_meter_falls_slowly_or_shows_every_level_by_its_smoothing():
    now = 100.0
    meter = Meter(lambda target: False, clock=lambda: now)
    meter.smooth("fall", 20.0)
    meter.feed(0.5)
    assert meter.take_level() == 11
    # 20 dB a second, 5 dB an LED: 2 LEDs in half a second, a rise at once
    now += 0.5
    meter.feed(0.001)
    assert meter.take_level() == 9
    meter.feed(0.5)
    assert meter.take_level() == 11
    # off: each level as it comes, also a dip by one LED
    meter.smooth("off", 20.0)
    meter.feed(0.3)
    assert meter.take_level() == 10


def test_a_meter_waits_until_the_audio_of_a_target_is_heard():
    now = 100.0
    latencies = {STREAM: 0.264, INPUT: 0.01}
    meter = Meter(lambda target: False, clock=lambda: now, latency=lambda target: latencies[target])

    # Bluetooth headphones: the peak waits as long as the audio takes, less the meter's own latency
    meter.feed_from(STREAM, 0.5)
    assert meter.take_level() is None
    now += 0.264 - OWN_LATENCY - 0.001
    assert meter.take_level() is None
    now += 0.001
    assert meter.take_level() == 11
    # an input is heard at once: no wait
    meter.feed_from(INPUT, 0.5)
    assert meter.take_level() == 11
    # a peak never overtakes one that waits, also when the latency got shorter (the headphones went)
    meter.feed_from(STREAM, 1.0)
    latencies[STREAM] = 0.0
    meter.feed_from(STREAM, 0.5)
    assert meter.take_level() is None
    now += 0.264 - OWN_LATENCY
    assert meter.take_level() == METER_MAX


def test_the_monitor_of_an_output_is_before_its_volume_the_audio_of_streams_and_inputs_after_it():
    # pre-fader: the monitor as it is, a stream or an input divided by its volume
    assert scale_of(OUTPUT, "pre_fader", 0.125) == 1.0
    assert scale_of(STREAM, "pre_fader", 0.125) == 8.0
    assert scale_of(INPUT, "pre_fader", 0.5) == 2.0
    # post-fader: the monitor times the volume, a stream or an input as it is
    assert scale_of(OUTPUT, "post_fader", 0.125) == 0.125
    assert scale_of(STREAM, "post_fader", 0.125) == 1.0
    assert scale_of(INPUT, "post_fader", 0.5) == 1.0


def test_a_meter_shows_the_level_at_its_point():
    gains = {STREAM: 0.125, OUTPUT: 0.5}
    pre = Meter(lambda target: False, gain=gains.get)
    post = Meter(lambda target: False, gain=gains.get, point="post_fader")

    for meter in (pre, post):
        # half the full scale after a volume of 50 % (0.125)
        meter.feed_from(STREAM, 0.0625)
    # before the fader it is the audio of the application: -6 dB
    assert pre.take_level() == 11
    # after it what plays: -24 dB
    assert post.take_level() == level_of(0.0625) == 8

    pre.feed_from(OUTPUT, 0.5)
    post.feed_from(OUTPUT, 0.5)
    assert pre.take_level() == 11
    assert post.take_level() == level_of(0.25)


async def idle(target: CaptureTarget, feed: Callable[[float], None], playing: Callable[[], bool], gain: object) -> None:
    await asyncio.Event().wait()


async def test_a_muted_strip_shows_0_at_once_instead_of_letting_the_meter_fall():
    gains: dict[CaptureTarget, float] = {STREAM: 0.5, INPUT: 0.5}
    now = 100.0
    meter = Meter(lambda target: True, clock=lambda: now, gain=gains.get, capturer=idle)
    meter.watch([STREAM, INPUT])
    # one of two muted, no audio: unknown, the device lets the meter fall
    gains[STREAM] = 0.0
    assert meter.take_level() is None
    # both muted: 0, also while it clipped
    meter.feed(1.0)
    assert meter.take_level() == METER_MAX
    gains[INPUT] = 0.0
    assert meter.take_level() == 0
    gains[INPUT] = 0.5
    assert meter.take_level() is None
    gains[INPUT] = 0.0
    # after the fader too
    meter.point = "post_fader"
    assert meter.take_level() == 0
    # the monitor of an output before the fader shows the level before Mute: unknown without audio
    meter.point = "pre_fader"
    meter.watch([OUTPUT])
    gains[OUTPUT] = 0.0
    assert meter.take_level() is None
    meter.close()
    await meter.wait_closed()


async def test_watches_its_targets_and_captures_again_after_a_capture_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(meter_module, "RESTART_DELAY", 0.01)
    starts = tmp_path / "starts"
    command = executable(tmp_path, f"echo started >> {starts}\n" + chunk_of(1.0))
    meter = Meter(lambda target: True, command)

    meter.watch([STREAM, OUTPUT])
    assert meter.targets == {STREAM, OUTPUT}
    # the capture ends after one chunk, and starts again
    await wait_for(lambda: starts.exists() and len(starts.read_text().splitlines()) >= 4)
    assert meter.take_level() == METER_MAX

    meter.watch([OUTPUT])
    assert meter.targets == {OUTPUT}
    meter.close()
    assert meter.targets == frozenset()
    await meter.wait_closed()
    assert child_processes() == set()


def test_a_capture_is_passive_and_says_whose_it_is():
    daemon = " ".join(capture_command(CaptureTarget("speaker", monitor=True), stdbuf=None))
    mixer = " ".join(capture_command(CaptureTarget("mic", monitor=False), stdbuf=None, application="xtouch-mixer"))

    assert 'application.name = "xtouch-daemon"' in daemon
    assert "node.passive = true" in daemon
    assert "stream.capture.sink = true" in daemon
    assert 'application.name = "xtouch-mixer"' in mixer
    assert "stream.capture.sink" not in mixer


def test_a_capture_records_at_a_low_rate_but_asks_the_graph_for_its_usual_one():
    argv = capture_command(OUTPUT, stdbuf=None)

    # the output must not start at a multiple of 8000 for the meter (e.g. 16000, an S/PDIF output at 32 kHz)
    assert argv[argv.index("--rate") + 1] == "8000"
    assert "node.rate = 1/48000" in argv[argv.index("-P") + 1]
