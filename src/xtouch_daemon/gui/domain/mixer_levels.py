"""
The meters of the mixer (`xtouch-mixer`), without Qt: what each strip meters (`level_targets`) and `LevelBank`, which
captures the strips in view with the meters of the daemon (`audio.meter.Meter`, passive `pw-record`s: they never wake
a device, never light the microphone indicator) and hands out their levels (LEDs lit, up to `METER_MAX`), falling as
the LEDs of the device fall.

A strip meters what you hear from it, after its volume and Mute (`post_fader`). Only the strips in view are captured,
so a long row of strips costs no more than the screen shows.
"""

import asyncio
import time
from collections.abc import Callable, Iterable, Mapping

from xtouch_daemon.audio.meter import Capturer, CaptureTarget, Meter
from xtouch_daemon.audio.model import AudioState, Direction
from xtouch_daemon.config.values import MeterSmoothing
from xtouch_daemon.gui.domain.mixer import DaemonView

INTERVAL = 0.05
"""Seconds between two readings of the levels: 20 a second, enough for LEDs that step."""
FALL = 1
"""LEDs a meter falls per reading without audio: from full to dark in about 0.7 s, as the device lets its LEDs fall."""
DEFAULT_SMOOTHING: tuple[MeterSmoothing, float, float] = ("dips", 20.0, 0.05)
"""How the meters keep from flickering without a daemon: the defaults of `behavior`."""


APPLICATION = "xtouch-mixer"
"""The mixer's name for the sound server: its connection and its meter captures, apart from the daemon's."""


def level_targets(key: str, audio: AudioState, daemon: DaemonView | None) -> frozenset[CaptureTarget]:
    """What the strip of `key` meters; none for a strip without a meter (a header)."""
    kind, _, id = key.partition(":")
    match kind:
        case "s":
            return frozenset({CaptureTarget(id, monitor=False)})
        case "r":
            capture = next((c for c in audio.captures if str(c.index) == id), None)
            if capture is None or capture.device is None:
                return frozenset()
            return frozenset({CaptureTarget(capture.device, monitor=capture.direction == Direction.OUTPUT)})
        case "o" | "i":
            output = kind == "o"
            device = audio.device(Direction.OUTPUT if output else Direction.INPUT, id)
            # a device with a boost: the sink or source of the boost, what applications play to or record from
            return frozenset({CaptureTarget(device.endpoint if device is not None else id, monitor=output)})
        case "c" if daemon is not None and (channel := daemon.channel(id)) is not None:
            streams = {CaptureTarget(str(index), monitor=False) for index in channel.streams}
            devices = {
                CaptureTarget(device.endpoint, monitor=device.direction == Direction.OUTPUT)
                for device in (*audio.outputs, *audio.inputs)
                if device.name in channel.devices
            }
            return frozenset(streams | devices)
        case _:
            return frozenset()


def plays(target: CaptureTarget, audio: AudioState) -> bool:
    """Whether audio flows at the target: a capture that gets none while it plays is started again."""
    if target.node is None:
        return False
    if target.node.isdigit():
        stream = audio.stream(int(target.node))
        return stream is not None and stream.playing
    device = audio.device(Direction.OUTPUT if target.monitor else Direction.INPUT, target.node)
    return device is not None and device.running


def gain(target: CaptureTarget, audio: AudioState) -> float | None:
    """The volume (with Mute) of the target, for the level after it; None while it is not known."""
    if target.node is None:
        return None
    if target.node.isdigit():
        stream = audio.stream(int(target.node))
        return None if stream is None else stream.gain
    device = audio.device(Direction.OUTPUT if target.monitor else Direction.INPUT, target.node)
    return None if device is None else device.gain


class LevelBank:
    """
    The meters of the strips in view, by the key of the strip. `watch()` says which strips to meter (captures start
    and end with them), `take()` gives every metered strip's level since the last call, 0..`protocol.METER_MAX` as the
    daemon sends them to the device. Lives in the event loop of the mixer's connection.
    """

    def __init__(self, capturer: Capturer | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self._capturer = capturer
        self._clock = clock
        self._audio = AudioState()
        self._meters: dict[str, Meter] = {}
        self._smoothing = DEFAULT_SMOOTHING
        self._shown: dict[str, int] = {}
        self._closing: set[asyncio.Task[None]] = set()
        """The ends of the meters that stopped: their captures still end their processes."""

    def update(self, audio: AudioState) -> None:
        """The sound server's state: whether targets play and their volumes."""
        self._audio = audio

    def smooth(self, smoothing: tuple[MeterSmoothing, float, float]) -> None:
        """How every meter keeps from flickering: the daemon's `meter_smoothing`, `meter_fall`, `meter_dip_hold`."""
        self._smoothing = smoothing
        for meter in self._meters.values():
            meter.smooth(*smoothing)

    def watch(self, targets: Mapping[str, Iterable[CaptureTarget]]) -> None:
        """Meters these strips (by key) with their targets; the others stop."""
        for key in [key for key in self._meters if key not in targets]:
            meter = self._meters.pop(key)
            self._shown.pop(key, None)
            meter.close()
            ending = asyncio.create_task(meter.wait_closed(), name=f"meter of {key} ends")
            self._closing.add(ending)
            ending.add_done_callback(self._closing.discard)
        for key, wanted in targets.items():
            meter = self._meters.get(key)
            if meter is None:
                meter = Meter(
                    lambda target: plays(target, self._audio),
                    clock=self._clock,
                    gain=lambda target: gain(target, self._audio),
                    point="post_fader",
                    capturer=self._capturer,
                    application=APPLICATION,
                )
                meter.smooth(*self._smoothing)
                self._meters[key] = meter
            wanted = frozenset(wanted)
            if meter.targets != wanted:
                meter.watch(wanted)

    def take(self) -> dict[str, int]:
        """
        The level of each strip metered, as the device shows it: a level at once (the smoothing decides it, as for the
        device), and without audio falling by `FALL` LEDs a reading.
        """
        for key, meter in self._meters.items():
            level = meter.take_level()
            before = self._shown.get(key, 0)
            self._shown[key] = level if level is not None else max(0, before - FALL)
        return dict(self._shown)

    async def run(self, show: Callable[[dict[str, int]], None]) -> None:
        """Shows the levels every INTERVAL while any is lit; quiet while all are dark (nothing to draw)."""
        dark = False
        while True:
            await asyncio.sleep(INTERVAL)
            levels = self.take()
            lit = any(levels.values())
            if lit or not dark:
                show(levels)
            dark = not lit

    async def close(self) -> None:
        """Ends every capture and waits until their processes ended."""
        self.watch({})
        await asyncio.gather(*self._closing)
