"""
What a change in the mixer (`xtouch-mixer`) does, without Qt: a change of a strip (`Change`) becomes a write to the
sound server (`write_of`) or, for a channel of the daemon, a request to the daemon (`act_of`, the `Act` of its live
view, the same code path as a button of the device). `Coalescer` runs the writes so that only the latest value per
control waits while one runs: a fader never queues up commands.

Plain changes go straight to the sound server through the mixer's own connection (see docs/development/design/mixer.md):
the mixer works without a daemon.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.model import AudioState, Direction
from xtouch_daemon.config.values import HideStreams
from xtouch_daemon.live.messages import Act

log = logging.getLogger(__name__)

FOLLOW_DEFAULT = "@default"
"""The value of the entry "Default" of where a stream plays to (a recording records): it follows the default."""


class MixerBackend(Protocol):
    """What the mixer needs of the sound server: `PulseBackend` has it, tests give a fake."""

    async def run(self, on_state: Callable[[AudioState], None]) -> None: ...
    def set_hide_streams(self, hide: HideStreams) -> None: ...
    async def set_device_volume(self, direction: Direction, name: str, percent: int) -> None: ...
    async def set_device_mute(self, direction: Direction, name: str, muted: bool) -> None: ...
    async def set_device_balance(self, direction: Direction, name: str, balance: float) -> None: ...
    async def set_default(self, direction: Direction, name: str) -> None: ...
    async def set_device_port(self, direction: Direction, name: str, port: str) -> None: ...
    async def set_card_profile(self, card: str, profile: str) -> None: ...
    async def set_stream_volume(self, index: int, percent: int) -> None: ...
    async def set_stream_mute(self, index: int, muted: bool) -> None: ...
    async def set_stream_balance(self, index: int, balance: float) -> None: ...
    async def move_stream(self, index: int, sink: str) -> None: ...
    async def set_capture_volume(self, index: int, percent: int) -> None: ...
    async def set_capture_mute(self, index: int, muted: bool) -> None: ...
    async def move_capture(self, index: int, source: str) -> None: ...
    async def follow_default_stream(self, index: int) -> None: ...
    async def follow_default_capture(self, index: int) -> None: ...
    async def set_device_channels(self, direction: Direction, name: str, values: tuple[float, ...]) -> None: ...
    async def set_stream_channels(self, index: int, values: tuple[float, ...]) -> None: ...
    async def set_capture_channels(self, index: int, values: tuple[float, ...]) -> None: ...


# -- writes ---------------------------------------------------------------------------------------------------------

type Write = Callable[[MixerBackend], Awaitable[None]]
"""A change of the sound server, run with the mixer's backend."""


class Control(StrEnum):
    """What a row changes."""

    VOLUME = "volume"
    MUTE = "mute"
    BALANCE = "balance"
    CHANNELS = "channels"
    """The volume of each channel (a tuple of fractions, 1.0 is 100 %)."""
    TARGET = "target"
    DEFAULT = "default"
    PORT = "port"
    PROFILE = "profile"
    CHOOSE = "choose"
    LOUDNESS = "loudness"
    LOUDNESS_PROFILE = "loudness_profile"
    VALUE = "value"
    """The value of a custom channel, in its units."""
    PRESS = "press"
    """A press of a button of a custom channel, by its name."""


@dataclass(frozen=True)
class Change:
    key: str
    """The key of the strip (see `mixer.mixer_strips`), or of a card (`k:<card>`)."""
    control: Control
    value: Any = None

    @property
    def slot(self) -> str:
        """Changes of the same slot replace each other while one runs."""
        return f"{self.key}/{self.control}"


def write_of(change: Change, audio: AudioState) -> Write | None:  # noqa: C901  # a dispatch: one case per kind of write
    """What `change` does to the sound server; None for a change that the strip can't make (or the daemon makes)."""
    kind, _, id = change.key.partition(":")
    value = change.value
    control = change.control
    match kind, control:
        case "s", Control.VOLUME:
            return lambda b: b.set_stream_volume(int(id), int(value))
        case "s", Control.MUTE:
            return lambda b: b.set_stream_mute(int(id), bool(value))
        case "s", Control.BALANCE:
            return lambda b: b.set_stream_balance(int(id), float(value))
        case "s", Control.TARGET if value == FOLLOW_DEFAULT:
            return lambda b: b.follow_default_stream(int(id))
        case "s", Control.TARGET:
            # pins it, also to the default output (see `audio.pins`)
            return lambda b: b.move_stream(int(id), str(value))
        case "s", Control.CHANNELS:
            return lambda b: b.set_stream_channels(int(id), tuple(value))
        case "r", Control.VOLUME:
            return lambda b: b.set_capture_volume(int(id), int(value))
        case "r", Control.MUTE:
            return lambda b: b.set_capture_mute(int(id), bool(value))
        case "r", Control.TARGET if value == FOLLOW_DEFAULT:
            return lambda b: b.follow_default_capture(int(id))
        case "r", Control.TARGET:
            return lambda b: b.move_capture(int(id), str(value))
        case "r", Control.CHANNELS:
            return lambda b: b.set_capture_channels(int(id), tuple(value))
        case (("o" | "i"), _):
            direction = Direction.OUTPUT if kind == "o" else Direction.INPUT
            match control:
                case Control.VOLUME:
                    return lambda b: b.set_device_volume(direction, id, int(value))
                case Control.MUTE:
                    return lambda b: b.set_device_mute(direction, id, bool(value))
                case Control.BALANCE:
                    return lambda b: b.set_device_balance(direction, id, float(value))
                case Control.CHANNELS:
                    return lambda b: b.set_device_channels(direction, id, tuple(value))
                case Control.DEFAULT:
                    return lambda b: b.set_default(direction, id)
                case Control.PORT:
                    return lambda b: b.set_device_port(direction, id, str(value))
                case Control.PROFILE:
                    device = audio.device(direction, id)
                    card = device.card if device is not None else None
                    if card is None:
                        return None
                    return lambda b: b.set_card_profile(card, str(value))
                case _:
                    return None
        case "k", Control.PROFILE:
            return lambda b: b.set_card_profile(id, str(value))
        case _:
            return None


def act_of(change: Change) -> Act | None:
    """
    The request to the daemon for a change of a channel's strip (`c:<id>`), the same as a button of its strip; None
    for a change of another strip, or one a channel can't make.
    """
    kind, _, id = change.key.partition(":")
    if kind != "c":
        return None
    target = f"channel:{id}"
    value: Any = change.value
    match change.control:
        case Control.VOLUME:
            return Act(target, "volume", {"volume": int(value)})
        case Control.MUTE:
            return Act(target, "mute", {"muted": bool(value)})
        case Control.CHOOSE:
            return Act(target, "choose", {"choice": str(value)})
        case Control.LOUDNESS:
            return Act(target, "loudness", {"on": bool(value)})
        case Control.LOUDNESS_PROFILE:
            return Act(target, "loudness_profile", {"profile": str(value)})
        case Control.VALUE:
            return Act(target, "value", {"value": float(value)})
        case Control.PRESS:
            return Act(target, "press", {"button": str(value)})
        case _:
            return None


class Coalescer:
    """
    Runs writes one after the other per slot (a control of a row), and of the writes that wait, only the latest: a
    slider dragged fast sends its last value once the previous command finished, never a queue of old ones. Lives in
    the event loop of the backend; `submit` is called in it.
    """

    def __init__(self, backend: MixerBackend, failed: Callable[[str], None]) -> None:
        self._backend = backend
        self._failed = failed
        self._waiting: dict[str, Write] = {}
        self._running: dict[str, asyncio.Task[None]] = {}

    def submit(self, slot: str, write: Write) -> None:
        self._waiting[slot] = write
        if slot not in self._running:
            self._running[slot] = asyncio.create_task(self._drain(slot))

    async def _drain(self, slot: str) -> None:
        try:
            while slot in self._waiting:
                write = self._waiting.pop(slot)
                try:
                    await write(self._backend)
                except AudioCommandError as e:
                    log.warning("The mixer: %s", e)
                    self._failed(str(e))
        finally:
            del self._running[slot]

    async def close(self) -> None:
        """Ends the writes that run (the window closes)."""
        tasks = list(self._running.values())
        self._waiting.clear()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
