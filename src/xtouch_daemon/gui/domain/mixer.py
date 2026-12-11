"""
The mixer of the GUI (the page Mixer), without Qt: what each row of a tab shows (`mixer_rows`), the tabs with their
counts (`tab_items`), what a change of a row does to the sound server (`write_of`), and the writes that keep only the
latest value per control while one runs (`Coalescer`), so a slider never queues up commands.

The mixer reads the sound server through its own connection and writes plain changes straight to it (see
docs/development/design/mixer.md, phase 1): it works without a daemon.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.model import AudioState, Card, Device, Direction

log = logging.getLogger(__name__)

MAX_VOLUME = 150
"""The end of a slider, in percent: above 100 % the sound server amplifies, as pavucontrol allows."""


class Tab(StrEnum):
    PLAYBACK = "playback"
    RECORDING = "recording"
    OUTPUTS = "outputs"
    INPUTS = "inputs"
    CARDS = "cards"


TAB_TITLES = {
    Tab.PLAYBACK: "Playback",
    Tab.RECORDING: "Recording",
    Tab.OUTPUTS: "Outputs",
    Tab.INPUTS: "Inputs",
    Tab.CARDS: "Cards",
}
EMPTY = {
    Tab.PLAYBACK: "No application plays sound right now.",
    Tab.RECORDING: "No application records right now.",
    Tab.OUTPUTS: "The sound server has no output.",
    Tab.INPUTS: "The sound server has no input.",
    Tab.CARDS: "The sound server has no sound card.",
}
"""What a tab says while it has no rows."""


class MixerBackend(Protocol):
    """What the mixer needs of the sound server: `PulseBackend` has it, tests give a fake."""

    async def run(self, on_state: Callable[[AudioState], None]) -> None: ...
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


# -- rows -----------------------------------------------------------------------------------------------------------


def _choices(pairs: list[tuple[str, str]], current: str | None) -> tuple[list[dict[str, str]], int]:
    """A combo box: its entries (`value`, `text`) and the index of `current`, -1 while it is none of them."""
    items = [{"value": value, "text": text} for value, text in pairs]
    index = next((i for i, (value, _) in enumerate(pairs) if value == current), -1)
    return items, index


def _row(kind: str, title: str, icon: str, **values: Any) -> dict[str, Any]:
    """A row with every value QML reads: the ones a kind has not are empty."""
    row: dict[str, Any] = {
        "kind": kind,
        "title": title,
        "detail": "",
        "icon": icon,
        "dim": False,
        "hasVolume": False,
        "volume": 0,
        "muted": False,
        "hasBalance": False,
        "balance": 0.0,
        "targets": [],
        "target": -1,
        "targetTip": "",
        "canDefault": False,
        "isDefault": False,
        "ports": [],
        "port": -1,
        "profiles": [],
        "profile": -1,
    }
    row.update(values)
    return row


def _output_icon(device: Device) -> str:
    name = device.name.lower()
    if name.startswith("bluez"):
        return "headphones-bluetooth"
    if "hdmi" in name or "displayport" in name:
        return "monitor-speaker"
    if any(port.name == device.port and "headphone" in port.name for port in device.ports):
        return "headphones"
    return "speaker"


def _profiles(card: Card | None) -> tuple[list[dict[str, str]], int]:
    if card is None:
        return [], -1
    pairs = [
        (profile.name, profile.description if profile.available else f"{profile.description} (unavailable)")
        for profile in card.profiles
    ]
    return _choices(pairs, card.profile)


def _device_row(audio: AudioState, device: Device) -> dict[str, Any]:
    output = device.direction == Direction.OUTPUT
    if output:
        users = sorted({stream.app for stream in audio.streams if stream.sink == device.name})
    else:
        users = sorted({c.app for c in audio.captures if c.device == device.name and c.direction == Direction.INPUT})
    ports, port = _choices(
        [(p.name, p.description if p.available is not False else f"{p.description} (unplugged)") for p in device.ports],
        device.port,
    )
    profiles, profile = _profiles(audio.card(device.card))
    verb = "Plays" if output else "Records"
    return _row(
        device.direction.value,
        device.description,
        _output_icon(device) if output else "microphone",
        detail=f"{verb}: {', '.join(users)}" if users else "",
        dim=not device.running,
        hasVolume=True,
        volume=device.volume,
        muted=device.muted,
        hasBalance=device.balance is not None,
        balance=device.balance or 0.0,
        canDefault=True,
        isDefault=audio.is_default(device),
        # one port is no choice
        ports=ports if len(ports) > 1 else [],
        port=port,
        profiles=profiles,
        profile=profile,
    )


def mixer_rows(audio: AudioState, tab: Tab) -> list[tuple[str, dict[str, Any]]]:
    """The rows of a tab, each with a stable key: `s:` a stream, `r:` a recording, `o:`/`i:` a device, `k:` a card."""
    match tab:
        case Tab.PLAYBACK:
            outputs = [(device.name, device.description) for device in audio.outputs]
            rows = []
            for stream in audio.streams:
                targets, target = _choices(outputs, stream.sink)
                rows.append(
                    (
                        f"s:{stream.index}",
                        _row(
                            "stream",
                            stream.app,
                            "play-circle-outline" if stream.playing else "pause-circle-outline",
                            detail=stream.media,
                            dim=stream.corked,
                            hasVolume=True,
                            volume=stream.volume,
                            muted=stream.muted,
                            hasBalance=stream.balance is not None,
                            balance=stream.balance or 0.0,
                            targets=targets,
                            target=target,
                            targetTip="The output it plays to",
                        ),
                    )
                )
            return rows
        case Tab.RECORDING:
            inputs = [(device.name, device.description) for device in audio.inputs]
            rows = []
            for capture in audio.captures:
                monitor = capture.direction == Direction.OUTPUT
                targets, target = _choices(inputs, None if monitor else capture.device)
                of = audio.device(Direction.OUTPUT, capture.device) if monitor and capture.device else None
                detail = capture.media
                if of is not None:
                    detail = f"{detail} · records {of.description}" if detail else f"Records {of.description}"
                rows.append(
                    (
                        f"r:{capture.index}",
                        _row(
                            "recording",
                            capture.app,
                            "record-circle-outline",
                            detail=detail,
                            dim=capture.corked,
                            hasVolume=True,
                            volume=capture.volume,
                            muted=capture.muted,
                            targets=targets,
                            target=target,
                            targetTip="The input it records",
                        ),
                    )
                )
            return rows
        case Tab.OUTPUTS:
            return [(f"o:{device.name}", _device_row(audio, device)) for device in audio.outputs]
        case Tab.INPUTS:
            return [(f"i:{device.name}", _device_row(audio, device)) for device in audio.inputs]
        case Tab.CARDS:
            rows = []
            for card in audio.cards:
                profiles, profile = _profiles(card)
                devices = [d.description for d in (*audio.outputs, *audio.inputs) if d.card == card.name]
                rows.append(
                    (
                        f"k:{card.name}",
                        _row(
                            "card",
                            card.description or card.name,
                            "expansion-card-variant",
                            detail=", ".join(devices) if devices else "No output or input in this profile",
                            profiles=profiles,
                            profile=profile,
                        ),
                    )
                )
            return rows


def tab_items(audio: AudioState, tab: Tab) -> list[dict[str, Any]]:
    """The tabs for a `Segmented`: `value`, `text` with the number of rows, `checked`."""
    counts = {
        Tab.PLAYBACK: len(audio.streams),
        Tab.RECORDING: len(audio.captures),
        Tab.OUTPUTS: len(audio.outputs),
        Tab.INPUTS: len(audio.inputs),
        Tab.CARDS: len(audio.cards),
    }
    return [{"value": t.value, "text": f"{TAB_TITLES[t]} {counts[t]}", "checked": t == tab, "tip": ""} for t in Tab]


# -- writes ---------------------------------------------------------------------------------------------------------

type Write = Callable[[MixerBackend], Awaitable[None]]
"""A change of the sound server, run with the mixer's backend."""


class Control(StrEnum):
    """What a row changes."""

    VOLUME = "volume"
    MUTE = "mute"
    BALANCE = "balance"
    TARGET = "target"
    DEFAULT = "default"
    PORT = "port"
    PROFILE = "profile"


@dataclass(frozen=True)
class Change:
    key: str
    """The key of the row (see `mixer_rows`)."""
    control: Control
    value: Any = None

    @property
    def slot(self) -> str:
        """Changes of the same slot replace each other while one runs."""
        return f"{self.key}/{self.control}"


def write_of(change: Change, audio: AudioState) -> Write | None:
    """What `change` does to the sound server; None for a change that the row can't make."""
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
        case "s", Control.TARGET:
            return lambda b: b.move_stream(int(id), str(value))
        case "r", Control.VOLUME:
            return lambda b: b.set_capture_volume(int(id), int(value))
        case "r", Control.MUTE:
            return lambda b: b.set_capture_mute(int(id), bool(value))
        case "r", Control.TARGET:
            return lambda b: b.move_capture(int(id), str(value))
        case (("o" | "i"), _):
            direction = Direction.OUTPUT if kind == "o" else Direction.INPUT
            match control:
                case Control.VOLUME:
                    return lambda b: b.set_device_volume(direction, id, int(value))
                case Control.MUTE:
                    return lambda b: b.set_device_mute(direction, id, bool(value))
                case Control.BALANCE:
                    return lambda b: b.set_device_balance(direction, id, float(value))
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
