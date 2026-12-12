"""
The sound server through its PulseAudio interface (`pipewire-pulse` with PipeWire): one connection that follows every
change by events, and carries out the commands of the strips.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pulsectl
import pulsectl_asyncio
from pulsectl import _pulsectl

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.loudness import PROPERTY as LOUDNESS_PROPERTY
from xtouch_daemon.audio.model import (
    DISCONNECTED,
    AudioFormat,
    AudioState,
    Capture,
    Card,
    Device,
    Direction,
    Port,
    Profile,
    Stream,
)
from xtouch_daemon.config.values import HideStreams

_LOGGER = logging.getLogger(__name__)

CLIENT_NAME = "xtouch-daemon"
RECONNECT_DELAY = 2.0
SETTLE_DELAY = 0.02
"""Events come in bursts (a new stream changes the stream, its sink and the server): one snapshot after them."""
EVENT_FACILITIES = ("sink", "source", "sink_input", "source_output", "server", "card")

PA_INVALID_INDEX = 0xFFFFFFFF

HOLD_SINK = "xtouch_hold"
"""
The node name of the hold sink: a null sink that is the default while a card switches its profile (see
`PulseBackend.set_card_profile`). Like the sinks of the loudness filters, it is no output of yours.
"""
HOLD_TIMEOUT = 4.0
"""Seconds a switch waits for a new sink of the card before it falls back to another output."""
HOLD_POLL = 0.1
"""Seconds between looks at the sinks, while a switch waits for the new sink."""
HOLD_SETTLE = 0.3
"""
Seconds the streams stay on the hold sink before the switch, and the hold sink stays after they moved to the new
output: a browser whose streams lose their sink right after a move pauses (0.2 s was enough where it was tried).
"""

PULSE_ERRORS = (pulsectl.PulseError, pulsectl.PulseDisconnected)
"""What pulsectl raises: `PulseDisconnected` (a lost connection) is not a `PulseError`."""


SAMPLE_FORMATS = (
    "U8",
    "ALAW",
    "ULAW",
    "S16LE",
    "S16BE",
    "F32LE",
    "F32BE",
    "S32LE",
    "S32BE",
    "S24LE",
    "S24BE",
    "S24_32LE",
    "S24_32BE",
)
"""PulseAudio's sample formats (`pa_sample_format_t`), by their number, as `pactl` names them short."""


def _keep_sample_spec(self: Any, struct: Any) -> None:
    """
    Copies the sample spec while the struct of libpulse is still there: pulsectl keeps the ctypes struct itself,
    which points into memory libpulse frees after its callback, so it reads garbage later.
    """
    spec = struct.sample_spec
    self.sample_spec = SimpleNamespace(format=int(spec.format), rate=int(spec.rate), channels=int(spec.channels))


for _info in (
    pulsectl.PulseSinkInfo,
    pulsectl.PulseSourceInfo,
    pulsectl.PulseSinkInputInfo,
    pulsectl.PulseSourceOutputInfo,
):
    _info._init_from_struct = _keep_sample_spec  # pyright: ignore[reportAttributeAccessIssue]


def _format(info: Any) -> AudioFormat | None:
    spec = getattr(info, "sample_spec", None)
    format = getattr(spec, "format", None)
    if not isinstance(format, int) or not 0 <= format < len(SAMPLE_FORMATS):
        return None
    rate, channels = int(getattr(spec, "rate", 0)), int(getattr(spec, "channels", 0))
    return AudioFormat(channels, rate, SAMPLE_FORMATS[format]) if rate > 0 and channels > 0 else None


def _channels(info: Any) -> tuple[tuple[float, ...], tuple[str, ...]]:
    """The volume of each channel and its position, both empty when they don't match."""
    values = tuple(float(value) for value in info.volume.values)
    positions = tuple(str(name) for name in getattr(info, "channel_list", None) or ())
    return (values, positions) if len(values) == len(positions) else ((), ())


def _id(properties: Any, key: str) -> int | None:
    value = properties.get(key, "") if properties is not None else ""
    return int(value) if value.isdigit() else None


def _percent(volume: Any) -> int:
    values = list(volume.values)
    return round(max(values) * 100) if values else 0


def _fraction(volume: Any) -> float | None:
    values = list(volume.values)
    return max(values) if values else None


def _state_running(state: Any) -> bool:
    return str(state).endswith("running") or state == "running"


def _sides(info: Any) -> tuple[list[int], list[int]]:
    """The indexes of the left and of the right channels."""
    names = list(getattr(info, "channel_list", None) or ())
    return [i for i, n in enumerate(names) if "left" in n], [i for i, n in enumerate(names) if "right" in n]


def balance_of(info: Any) -> float | None:
    """Like PulseAudio's `pa_cvolume_get_balance`: -1 only left .. 1 only right, None without both sides."""
    values = list(info.volume.values)
    left_channels, right_channels = _sides(info)
    if not left_channels or not right_channels:
        return None
    left = max(values[i] for i in left_channels)
    right = max(values[i] for i in right_channels)
    if left == right:
        return 0.0
    return 1 - left / right if right > left else -1 + right / left


def balanced_volume(info: Any, balance: float) -> list[float]:
    """The channel volumes for `balance`: the louder side keeps the volume, the other one is turned down."""
    values = list(info.volume.values)
    left_channels, right_channels = _sides(info)
    top = max((values[i] for i in left_channels + right_channels), default=0.0)
    balance = max(-1.0, min(1.0, balance))
    for i in left_channels:
        values[i] = top * (1 - max(0.0, balance))
    for i in right_channels:
        values[i] = top * (1 + min(0.0, balance))
    return values


def _port(info: Any) -> Port:
    available = getattr(info, "available", None)
    return Port(
        name=info.name,
        description=info.description or info.name,
        available=None if available is None or available == "unknown" else available == "yes",
    )


def _device(info: Any, direction: Direction, cards: dict[int, str]) -> Device:
    active = getattr(info, "port_active", None)
    channels, positions = _channels(info)
    properties = getattr(info, "proplist", None)
    return Device(
        name=info.name,
        description=info.description or info.name,
        direction=direction,
        volume=_percent(info.volume),
        muted=bool(info.mute),
        running=_state_running(info.state),
        card=cards.get(info.card),
        balance=balance_of(info),
        fraction=_fraction(info.volume),
        ports=tuple(_port(port) for port in getattr(info, "port_list", None) or ()),
        port=active.name if active is not None else None,
        channels=channels,
        positions=positions,
        format=_format(info),
        # pipewire-pulse gives a node its serial as its index
        serial=_id(properties, "object.serial")
        or (info.index if isinstance(getattr(info, "index", None), int) else None),
        node=_id(properties, "object.id"),
    )


def _card(info: Any) -> Card:
    return Card(
        name=info.name,
        profile=info.profile_active.name,
        profiles=tuple(
            Profile(profile.name, profile.description or profile.name, bool(getattr(profile, "available", True)))
            for profile in info.profile_list
        ),
        description=info.proplist.get("device.description", ""),
    )


def _stream(info: Any, sinks: dict[int, str]) -> Stream:
    properties = info.proplist
    binary = properties.get("application.process.binary", "")
    channels, positions = _channels(info)
    return Stream(
        index=info.index,
        app=_app(properties, binary, info),
        binary=binary,
        volume=_percent(info.volume),
        muted=bool(info.mute),
        corked=bool(info.corked),
        balance=balance_of(info),
        pid=int(pid) if (pid := properties.get("application.process.id", "")).isdigit() else None,
        fraction=_fraction(info.volume),
        sink=sinks.get(getattr(info, "sink", -1)),
        loudness=properties.get(LOUDNESS_PROPERTY) or None,
        media=properties.get("media.name", ""),
        event=_is_event(properties),
        channels=channels,
        positions=positions,
        format=_format(info),
        node=_id(properties, "object.id"),
    )


EVENT_ROLES = ("event", "notification")
"""The `media.role` of a sound that only tells of something (a message came) and is gone in a moment."""


def _is_event(properties: Any) -> bool:
    return bool(properties.get("event.id")) or properties.get("media.role", "").lower() in EVENT_ROLES


def _is_filter(info: Any) -> bool:
    """Whether a sink or a stream belongs to a loudness filter of a channel (see `audio.loudness`)."""
    return bool(getattr(info, "proplist", {}).get(LOUDNESS_PROPERTY))


FILTER_CHAIN_GROUP = "filter-chain-"
"""The start of the `node.link-group` of the nodes of a filter chain (`libpipewire-module-filter-chain`)."""


def _is_hidden(info: Any, hide: HideStreams) -> bool:
    """
    Whether a stream is half of a filter chain (`filters`) or of any virtual device (`virtual`): it plays (records)
    what the other half made, it is no application. The halves of a virtual device share a `node.link-group`.
    """
    group = getattr(info, "proplist", {}).get("node.link-group", "")
    if hide == "virtual":
        return bool(group)
    return hide == "filters" and group.startswith(FILTER_CHAIN_GROUP)


def _app(properties: Any, binary: str, info: Any) -> str:
    """
    The name of a stream's application: its `application.name`, else its binary. Some native PipeWire programs set
    neither (OpenAL's PipeWire backend, e.g. Telegram's notifications): their node name is theirs, while the stream's
    name is a generic "Playback Stream".
    """
    return properties.get("application.name") or binary or properties.get("node.name") or info.name or f"#{info.index}"


def _is_passive(info: Any) -> bool:
    properties = info.proplist
    return properties.get("node.passive") == "true" or properties.get("stream.monitor") == "true"


def _capture(info: Any, targets: dict[int, tuple[str, Direction]]) -> Capture:
    properties = info.proplist
    binary = properties.get("application.process.binary", "")
    device, direction = targets.get(info.source, (None, None))
    channels, positions = _channels(info) if hasattr(info, "volume") else ((), ())
    return Capture(
        index=info.index,
        app=_app(properties, binary, info),
        binary=binary,
        device=device,
        direction=direction,
        corked=bool(info.corked),
        volume=_percent(info.volume) if hasattr(info, "volume") else 100,
        muted=bool(getattr(info, "mute", False)),
        media=properties.get("media.name", ""),
        channels=channels,
        positions=positions,
        format=_format(info),
        node=_id(properties, "object.id"),
    )


def _is_monitor(source: Any) -> bool:
    return getattr(source, "monitor_of_sink", PA_INVALID_INDEX) not in (PA_INVALID_INDEX, None)


class Volume(pulsectl.PulseVolumeInfo):
    """
    Channel volumes for the sound server, up to PulseAudio's limit. pulsectl's own stop at 153 %
    (`PA_VOLUME_UI_MAX`, where the sliders of pavucontrol end), below the 200 % a strip may reach.
    """

    def to_struct(self) -> Any:
        assert self.values is not None, "made from channel volumes"
        values = tuple(min(_pulsectl.PA_VOLUME_MAX, round(v * _pulsectl.PA_VOLUME_NORM)) for v in self.values)
        return _pulsectl.PA_CVOLUME(len(values), values)


def scaled_volume(values: list[float], percent: int) -> list[float]:
    """The channel volumes for `percent`, keeping the balance between the channels: the loudest gets `percent`."""
    target = max(0, percent) / 100
    top = max(values, default=0.0)
    if top <= 0:
        return [target] * len(values)
    return [value / top * target for value in values]


type PulseFactory = Callable[[str], Any]


class PulseBackend:
    def __init__(
        self,
        pulse_factory: PulseFactory = pulsectl_asyncio.PulseAsync,
        client_name: str = CLIENT_NAME,
        hide_streams: HideStreams = "filters",
    ):
        self._factory = pulse_factory
        self._client_name = client_name
        self._hide_streams: HideStreams = hide_streams
        """The streams that are no applications (`behavior.hide_streams`)."""
        self._wake: Callable[[], None] | None = None
        """Takes a new snapshot, while connected; from any thread."""
        self._pulse: Any = None
        self._switching = asyncio.Lock()
        self._profiles: dict[str, str] = {}
        """The profile each card was asked for last: a switch asked for before it is skipped."""

    async def run(self, on_state: Callable[[AudioState], None]) -> None:
        was_connected = True
        while True:
            try:
                async with self._factory(self._client_name) as pulse:
                    self._pulse = pulse
                    _LOGGER.info("Connected to the sound server")
                    was_connected = True
                    await self._follow(pulse, on_state)
            except (*PULSE_ERRORS, OSError) as e:
                if was_connected:
                    _LOGGER.warning(f"Lost the sound server ({e}), connecting again every {RECONNECT_DELAY:.0f}s")
                was_connected = False
            finally:
                self._pulse = None
            on_state(DISCONNECTED)
            await asyncio.sleep(RECONNECT_DELAY)

    def set_hide_streams(self, hide: HideStreams) -> None:
        """
        Hides other streams from now on: a new state follows at once. Safe from another thread (the mixer's window
        calls it from its own).
        """
        if hide != self._hide_streams:
            self._hide_streams = hide
            if (wake := self._wake) is not None:
                wake()

    async def _follow(self, pulse: Any, on_state: Callable[[AudioState], None]) -> None:
        changed = asyncio.Event()
        loop = asyncio.get_running_loop()

        def wake() -> None:
            with contextlib.suppress(RuntimeError):  # the loop ended meanwhile
                loop.call_soon_threadsafe(changed.set)

        async def listen() -> None:
            try:
                async for _ in pulse.subscribe_events(*EVENT_FACILITIES):
                    changed.set()
            finally:
                # wakes the loop below, which then sees the listener ended
                changed.set()

        listener = asyncio.create_task(listen())
        self._wake = wake
        try:
            on_state(await self.snapshot(pulse, self._hide_streams))
            while True:
                await changed.wait()
                if listener.done():
                    listener.result()
                    raise pulsectl.PulseDisconnected("the event subscription ended")
                await asyncio.sleep(SETTLE_DELAY)
                changed.clear()
                on_state(await self.snapshot(pulse, self._hide_streams))
        finally:
            self._wake = None
            listener.cancel()
            with contextlib.suppress(asyncio.CancelledError, *PULSE_ERRORS):
                await listener

    @staticmethod
    async def snapshot(pulse: Any, hide_streams: HideStreams = "filters") -> AudioState:
        """
        The state of the sound server. The streams of the loudness filters are its `filters`, whatever `hide_streams`
        says; the others it names are in no list (their sinks and sources stay outputs and inputs).
        """
        server = await pulse.server_info()
        sinks = await pulse.sink_list()
        sources = await pulse.source_list()
        sink_inputs = await pulse.sink_input_list()
        source_outputs = await pulse.source_output_list()
        cards = await pulse.card_list()
        card_names = {card.index: card.name for card in cards}
        sink_names = {sink.index: sink.name for sink in sinks}
        # what a capture records: an input, or the monitor of an output
        targets = {
            source.index: (sink_names[source.monitor_of_sink], Direction.OUTPUT)
            if _is_monitor(source)
            else (source.name, Direction.INPUT)
            for source in sources
            if not _is_monitor(source) or source.monitor_of_sink in sink_names
        }
        streams = tuple(
            _stream(sink_input, sink_names)
            for sink_input in sink_inputs
            # the loudness filters are filter chains too: they stay apart, as `filters`
            if _is_filter(sink_input) or not _is_hidden(sink_input, hide_streams)
        )
        return AudioState(
            # the sinks of the loudness filters are no outputs of yours
            outputs=tuple(
                _device(sink, Direction.OUTPUT, card_names)
                for sink in sinks
                if not _is_filter(sink) and sink.name != HOLD_SINK
            ),
            # the monitors of the outputs are sources too, they are not inputs
            inputs=tuple(_device(source, Direction.INPUT, card_names) for source in sources if not _is_monitor(source)),
            streams=tuple(stream for stream in streams if stream.loudness is None),
            filters=tuple(stream for stream in streams if stream.loudness is not None),
            captures=tuple(
                _capture(output, targets)
                for output in source_outputs
                if not _is_passive(output) and not _is_hidden(output, hide_streams)
            ),
            cards=tuple(_card(card) for card in cards),
            default_output=server.default_sink_name or None,
            default_input=server.default_source_name or None,
        )

    # -- commands -------------------------------------------------------------------------------------------------

    def _connected(self) -> Any:
        if self._pulse is None:
            raise AudioCommandError("not connected to the sound server")
        return self._pulse

    async def _device_info(self, direction: Direction, name: str) -> Any:
        pulse = self._connected()
        try:
            if direction == Direction.OUTPUT:
                return await pulse.get_sink_by_name(name)
            return await pulse.get_source_by_name(name)
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no {direction} {name!r}: {e}") from e

    async def _stream_info(self, index: int) -> Any:
        try:
            return await self._connected().sink_input_info(index)
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no stream #{index}: {e}") from e

    async def _call(self, what: str, call: Any) -> None:
        try:
            await call
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"{what} failed: {e}") from e

    async def set_device_volume(self, direction: Direction, name: str, percent: int) -> None:
        info = await self._device_info(direction, name)
        volume = Volume(scaled_volume(list(info.volume.values), percent))
        await self._call(f"setting the volume of {name}", self._connected().volume_set(info, volume))

    async def set_device_mute(self, direction: Direction, name: str, muted: bool) -> None:
        info = await self._device_info(direction, name)
        await self._call(f"muting {name}", self._connected().mute(info, muted))

    async def set_device_balance(self, direction: Direction, name: str, balance: float) -> None:
        info = await self._device_info(direction, name)
        volume = Volume(balanced_volume(info, balance))
        await self._call(f"setting the balance of {name}", self._connected().volume_set(info, volume))

    async def set_default(self, direction: Direction, name: str) -> None:
        # after a profile switch that runs: a default set during its hold pulls the streams off the hold sink
        async with self._switching:
            info = await self._device_info(direction, name)
            _LOGGER.debug(f"default: {name}")
            await self._call(f"making {name} the default", self._connected().default_set(info))

    async def set_stream_balance(self, index: int, balance: float) -> None:
        info = await self._stream_info(index)
        volume = Volume(balanced_volume(info, balance))
        await self._call(f"setting the balance of stream #{index}", self._connected().volume_set(info, volume))

    async def set_card_profile(self, card: str, profile: str) -> None:
        pulse = self._connected()
        self._profiles[card] = profile
        async with self._switching:
            if self._profiles.get(card) != profile:
                _LOGGER.debug(f"{card} to {profile}: skipped, another profile was asked for since")
                return
            # inside the lock: a switch before this one may have changed the card
            try:
                info = await pulse.get_card_by_name(card)
                before = {s.index for s in await pulse.sink_list() if s.card == info.index}
            except PULSE_ERRORS as e:
                raise AudioCommandError(f"no card {card!r}: {e}") from e
            if info.profile_active.name == profile:
                _LOGGER.debug(f"{card} to {profile}: skipped, it is in it")
                return
            hold = await self._hold_default(pulse, info)
            _LOGGER.debug(f"{card} to {profile}, hold: {hold is not None}, sinks before: {sorted(before)}")
            if hold is not None:
                await asyncio.sleep(HOLD_SETTLE)
            switched = False
            try:
                await self._call(f"switching {card} to {profile}", pulse.card_profile_set(info, profile))
                switched = True
            finally:
                if hold is not None:
                    # a real output is the default before the hold sink goes, also after a failed switch
                    try:
                        await self._leave_hold(pulse, info, before if switched else set())
                        await asyncio.sleep(HOLD_SETTLE)
                    finally:
                        await self._unload_hold(pulse, hold)

    async def _hold_default(self, pulse: Any, card: Any) -> int | None:
        """
        Loads the hold sink, makes it the default and moves the streams of the card's outputs to it, when the default
        output is one of the card: a browser pauses when the sink at the end of its streams goes away, e.g. the one
        the loudness filter it plays to plays to. Returns the module, None without a hold.
        """
        try:
            server = await pulse.server_info()
            sinks = await pulse.sink_list()
            if not any(s.name == server.default_sink_name and s.card == card.index for s in sinks):
                return None
            module = await pulse.module_load(
                "module-null-sink", f"sink_name={HOLD_SINK} sink_properties=device.description={HOLD_SINK}"
            )
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"no hold sink for the switch of {card.name}: {e}")
            return None
        try:
            hold = await pulse.get_sink_by_name(HOLD_SINK)
            await pulse.default_set(hold)
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"the hold sink can't be the default: {e}")
            await self._unload_hold(pulse, module)
            return None
        await self._move_streams(pulse, {s.index for s in sinks if s.card == card.index}, hold)
        return module

    @staticmethod
    async def _move_streams(pulse: Any, sinks: set[int], target: Any) -> None:
        """Moves the streams that play to one of `sinks` to `target`; a stream that can't move stays."""
        try:
            streams = [s for s in await pulse.sink_input_list() if s.sink in sinks]
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"no streams to move to {target.name}: {e}")
            return
        for stream in streams:
            try:
                await pulse.sink_input_move(stream.index, target.index)
            except PULSE_ERRORS as e:
                _LOGGER.warning(f"stream #{stream.index} stays where it is: {e}")

    async def _leave_hold(self, pulse: Any, card: Any, old: set[int]) -> None:
        """
        Makes a real output the default again, the new one of the card, else any, and moves the streams of the hold
        sink to it, before the hold sink goes. The sinks in `old` (of the profile before) don't count as new: right
        after a switch the sound server may still list them.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + HOLD_TIMEOUT
        target = None
        while True:
            try:
                sinks = [s for s in await pulse.sink_list() if s.name != HOLD_SINK and not _is_filter(s)]
            except PULSE_ERRORS as e:
                _LOGGER.warning(f"no sinks to leave the hold sink for: {e}")
                return
            target = next((s for s in sinks if s.card == card.index and s.index not in old), None)
            if target is not None or loop.time() >= deadline:
                break
            await asyncio.sleep(HOLD_POLL)
        # a profile that kept its sink, or a card without one now
        target = target or next((s for s in sinks if s.card == card.index), None) or (sinks[0] if sinks else None)
        if target is None:
            return
        _LOGGER.debug(f"leaving the hold for {target.name}")
        try:
            await pulse.default_set(target)
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"{target.name} can't be the default: {e}")
        try:
            hold = await pulse.get_sink_by_name(HOLD_SINK)
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"the hold sink is gone: {e}")
            return
        await self._move_streams(pulse, {hold.index}, target)

    @staticmethod
    async def _unload_hold(pulse: Any, module: int) -> None:
        try:
            await pulse.module_unload(module)
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"the hold sink stays: {e}")

    async def set_stream_volume(self, index: int, percent: int) -> None:
        info = await self._stream_info(index)
        volume = Volume(scaled_volume(list(info.volume.values), percent))
        await self._call(f"setting the volume of stream #{index}", self._connected().volume_set(info, volume))

    async def set_stream_mute(self, index: int, muted: bool) -> None:
        info = await self._stream_info(index)
        await self._call(f"muting stream #{index}", self._connected().mute(info, muted))

    async def move_stream(self, index: int, sink: str) -> None:
        pulse = self._connected()
        try:
            target = await pulse.get_sink_by_name(sink)
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no output {sink!r}: {e}") from e
        await self._call(f"moving stream #{index} to {sink}", pulse.sink_input_move(index, target.index))

    # -- commands of the mixer (the GUI) --------------------------------------------------------------------------

    async def set_device_port(self, direction: Direction, name: str, port: str) -> None:
        info = await self._device_info(direction, name)
        await self._call(f"switching {name} to the port {port}", self._connected().port_set(info, port))

    async def _capture_info(self, index: int) -> Any:
        try:
            return await self._connected().source_output_info(index)
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no recording #{index}: {e}") from e

    async def set_capture_volume(self, index: int, percent: int) -> None:
        info = await self._capture_info(index)
        volume = Volume(scaled_volume(list(info.volume.values), percent))
        await self._call(
            f"setting the volume of recording #{index}", self._connected().source_output_volume_set(index, volume)
        )

    async def set_capture_mute(self, index: int, muted: bool) -> None:
        await self._call(f"muting recording #{index}", self._connected().source_output_mute(index, muted))

    async def move_capture(self, index: int, source: str) -> None:
        pulse = self._connected()
        try:
            target = await pulse.get_source_by_name(source)
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no input {source!r}: {e}") from e
        await self._call(f"moving recording #{index} to {source}", pulse.source_output_move(index, target.index))

    # -- volumes per channel (the mixer, unlocked) -----------------------------------------------------------------

    async def set_device_channels(self, direction: Direction, name: str, values: tuple[float, ...]) -> None:
        """The volume of each channel, 1.0 is 100 %, in the order of `Device.positions`."""
        info = await self._device_info(direction, name)
        volume = Volume(_fit(list(info.volume.values), values))
        await self._call(f"setting the channels of {name}", self._connected().volume_set(info, volume))

    async def set_stream_channels(self, index: int, values: tuple[float, ...]) -> None:
        info = await self._stream_info(index)
        volume = Volume(_fit(list(info.volume.values), values))
        await self._call(f"setting the channels of stream #{index}", self._connected().volume_set(info, volume))

    async def set_capture_channels(self, index: int, values: tuple[float, ...]) -> None:
        info = await self._capture_info(index)
        volume = Volume(_fit(list(info.volume.values), values))
        await self._call(
            f"setting the channels of recording #{index}", self._connected().source_output_volume_set(index, volume)
        )


def _fit(current: list[float], values: tuple[float, ...]) -> list[float]:
    """`values` for a device or stream with `current`: a change of its channels meanwhile keeps the current ones."""
    if len(values) != len(current):
        raise AudioCommandError(f"{len(values)} channel volumes for {len(current)} channels")
    return [max(0.0, value) for value in values]


class SoundServerError(Exception):
    """The sound server could not be reached, with a message for the user."""


async def _read_state(client_name: str, hide_streams: HideStreams) -> AudioState:
    async with pulsectl_asyncio.PulseAsync(client_name) as pulse:
        return await PulseBackend.snapshot(pulse, hide_streams)


def follow_state(
    client_name: str,
    on_state: Callable[[AudioState], None],
    pulse_factory: PulseFactory = pulsectl_asyncio.PulseAsync,
    *,
    hide_streams: HideStreams = "filters",
) -> None:
    """
    Calls `on_state` with the state of the sound server, then after each change of it, with `DISCONNECTED` while it
    can't be reached (for the tools around the daemon, in a thread of their own). Returns when `on_state` raises.
    """
    asyncio.run(PulseBackend(pulse_factory, client_name, hide_streams).run(on_state))


def read_state(client_name: str, *, hide_streams: HideStreams = "filters") -> AudioState:
    """The state of the sound server right now, from a connection of its own (for the tools around the daemon)."""
    try:
        return asyncio.run(_read_state(client_name, hide_streams))
    except Exception as e:
        raise SoundServerError(f"can't reach the sound server (is pipewire-pulse running?): {e}") from e
