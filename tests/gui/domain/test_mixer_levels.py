import asyncio
from collections.abc import Callable

from xtouch_daemon.audio.meter import CaptureTarget
from xtouch_daemon.audio.model import AudioState, Capture, Device, Direction, Stream
from xtouch_daemon.gui.domain.mixer import DaemonView
from xtouch_daemon.gui.domain.mixer_levels import FALL, LevelBank, gain, level_targets, plays
from xtouch_daemon.live.messages import ChannelView

AUDIO = AudioState(
    outputs=(Device("phones", "Phones", Direction.OUTPUT, 100, False, True),),
    inputs=(Device("mic", "Mic", Direction.INPUT, 100, False, True),),
    streams=(Stream(7, "Firefox", "firefox", 100, False, False, sink="phones"),),
    captures=(Capture(3, "OBS", "obs", "phones", Direction.OUTPUT, False),),
)


def test_each_strip_meters_what_you_hear_from_it():
    daemon = DaemonView(channels=(ChannelView("main", devices=("phones",), streams=(7,)),))

    assert level_targets("s:7", AUDIO, None) == {CaptureTarget("7", monitor=False)}
    assert level_targets("o:phones", AUDIO, None) == {CaptureTarget("phones", monitor=True)}
    assert level_targets("i:mic", AUDIO, None) == {CaptureTarget("mic", monitor=False)}
    # a recording of what an output plays: that output's monitor
    assert level_targets("r:3", AUDIO, None) == {CaptureTarget("phones", monitor=True)}
    assert level_targets("c:main", AUDIO, daemon) == {CaptureTarget("7", False), CaptureTarget("phones", True)}
    assert level_targets("h:playback", AUDIO, None) == frozenset()
    assert level_targets("r:99", AUDIO, None) == frozenset()


def test_a_meter_knows_whether_sound_flows_and_how_loud_it_is_set():
    stream, monitor, gone = CaptureTarget("7", False), CaptureTarget("phones", True), CaptureTarget("gone", False)

    assert (plays(stream, AUDIO), plays(monitor, AUDIO), plays(gone, AUDIO)) == (True, True, False)
    assert plays(CaptureTarget(None, False), AUDIO) is False
    assert (gain(stream, AUDIO), gain(monitor, AUDIO)) == (1.0, 1.0)
    assert (gain(gone, AUDIO), gain(CaptureTarget("8", False), AUDIO), gain(CaptureTarget(None, False), AUDIO)) == (
        None,
        None,
        None,
    )


class FakeCaptures:
    """Captures that feed the peaks a test gives them, and count how many run."""

    def __init__(self) -> None:
        self.feeds: dict[CaptureTarget, Callable[[float], None]] = {}

    async def __call__(
        self,
        target: CaptureTarget,
        feed: Callable[[float], None],
        playing: Callable[[], bool],
        gain: Callable[[], float | None],
    ) -> None:
        self.feeds[target] = feed
        try:
            await asyncio.Event().wait()
        finally:
            del self.feeds[target]


async def test_the_strips_in_view_are_captured_and_their_meters_fall_like_the_device():
    captures = FakeCaptures()
    bank = LevelBank(captures, clock=asyncio.get_running_loop().time)
    bank.update(AUDIO)
    stream = CaptureTarget("7", monitor=False)

    bank.watch({"s:7": {stream}})
    await asyncio.sleep(0)
    captures.feeds[stream](0.01)  # -40 dB
    quiet = bank.take()["s:7"]
    falling = bank.take()["s:7"]
    captures.feeds[stream](1.0)  # full scale: the clip LED
    clipped = bank.take()["s:7"]
    captures.feeds[stream](0.01)  # louder sound jumps up, quieter sound lets it fall
    after = bank.take()["s:7"]

    assert (quiet, falling) == (4, 4 - FALL)
    assert (clipped, after) == (14, 14)  # the clip LED holds a moment, as on the device
    # out of view, its capture ends
    bank.watch({})
    await bank.close()
    assert captures.feeds == {}


async def test_the_meters_keep_from_flickering_as_the_daemon_says():
    now = 100.0
    captures = FakeCaptures()
    bank = LevelBank(captures, clock=lambda: now)
    bank.update(AUDIO)
    stream = CaptureTarget("7", monitor=False)
    bank.watch({"s:7": {stream}})
    await asyncio.sleep(0)

    # the daemon's "fall" at 20 dB a second: 2 LEDs in half a second, not to the quiet level at once
    bank.smooth(("fall", 20.0, 0.05))
    captures.feeds[stream](0.5)
    assert bank.take()["s:7"] == 11
    now += 0.5
    captures.feeds[stream](0.001)
    assert bank.take()["s:7"] == 9
    # "off": a drop shows at once, as the device shows each level it gets
    bank.smooth(("off", 20.0, 0.05))
    captures.feeds[stream](0.5)
    assert bank.take()["s:7"] == 11
    captures.feeds[stream](0.01)
    assert bank.take()["s:7"] == 4
    await bank.close()
