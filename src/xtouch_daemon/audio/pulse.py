"""
The sound server through its PulseAudio interface (`pipewire-pulse` with PipeWire): one connection that follows every
change by events, and carries out the commands of the strips.
"""

import asyncio
import contextlib
import inspect
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pulsectl
import pulsectl_asyncio
from pulsectl import _pulsectl

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.boost import DECIBELS as BOOST_DECIBELS
from xtouch_daemon.audio.boost import PROPERTY as BOOST_PROPERTY
from xtouch_daemon.audio.loudness import PROPERTY as LOUDNESS_PROPERTY
from xtouch_daemon.audio.model import (
    DISCONNECTED,
    AudioFormat,
    AudioState,
    Boost,
    Capture,
    Card,
    Device,
    Direction,
    NodeKind,
    OwnNode,
    Port,
    Profile,
    Stream,
)
from xtouch_daemon.audio.restore import Restores
from xtouch_daemon.config.values import HideStreams
from xtouch_daemon.system.processes import alive
from xtouch_daemon.system.tasks import answered, describe, timed_out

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

HOLD_PID = "xtouch.hold.pid"
"""
The property of the hold sink with the process that loaded it: a connection clears only the hold sink of a process
that ended, or its own, never one that another process (the daemon, the mixer) switches with right now.
"""

SOUND_SERVER = "sound server"
"""Its name in the log and in the metrics of timeouts (`system.tasks.timed_out()`)."""
PULSE_TIMEOUT = 5.0
"""
Seconds a call to the sound server may take. PipeWire answers in milliseconds, a whole snapshot takes a few hundred
at most: one that takes longer hangs (a bug of PipeWire, a Bluetooth device in trouble). It counts as a lost
connection, and the backend connects again.
"""
CONNECT_TIMEOUT = 5.0
"""Seconds connecting to the sound server may take."""
PROFILE_TIMEOUT = 10.0
"""
Seconds a card may take to switch its profile: a Bluetooth headset that goes to its headset profile takes a second or
two, more on a busy radio.
"""
DEADLINES = {"card_profile_set": PROFILE_TIMEOUT}
"""The calls that may take longer than `PULSE_TIMEOUT`, by their name in pulsectl."""


class PulseTimeout(pulsectl.PulseDisconnected):
    """A call to the sound server got no answer within its deadline: the connection counts as lost."""


PULSE_ERRORS = (pulsectl.PulseError, pulsectl.PulseDisconnected)
"""What pulsectl raises: `PulseDisconnected` (a lost connection) is not a `PulseError`. `PulseTimeout` is one too."""


class Deadlines:
    """
    A connection to the sound server (pulsectl's) whose calls each end within their deadline (`PULSE_TIMEOUT`,
    `DEADLINES`): pulsectl has none. A call that misses it raises PulseTimeout, and the connection counts as lost
    (`lost`): every later call fails at once, and `on_lost()` tells the backend to connect again.
    """

    def __init__(self, pulse: Any) -> None:
        self.pulse = pulse
        self.lost = False
        self.on_lost: Callable[[], None] = lambda: None

    def __getattr__(self, name: str) -> Any:
        method = getattr(self.pulse, name)
        if not callable(method):
            return method

        def call(*args: Any, **kwargs: Any) -> Any:
            result = method(*args, **kwargs)
            # the event subscription (an async iterator) ends with the connection
            return self._within(name, result) if inspect.isawaitable(result) else result

        return call

    async def _within(self, name: str, call: Awaitable[Any]) -> Any:
        if self.lost:
            if inspect.iscoroutine(call):
                call.close()
            raise PulseTimeout(f"{name}: the connection hangs")
        seconds = DEADLINES.get(name, PULSE_TIMEOUT)
        try:
            async with asyncio.timeout(seconds):
                result = await call
        except TimeoutError:
            self.lost = True
            timed_out(SOUND_SERVER, name, seconds)
            self.on_lost()
            raise PulseTimeout(f"{name} got no answer within {seconds:g} s") from None
        answered(SOUND_SERVER)
        return result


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
        serial=_id(properties, "object.serial"),
        ready=bool(list(info.volume.values)),
    )


EVENT_ROLES = ("event", "notification")
"""The `media.role` of a sound that only tells of something (a message came) and is gone in a moment."""


def _is_event(properties: Any) -> bool:
    return bool(properties.get("event.id")) or properties.get("media.role", "").lower() in EVENT_ROLES


def _is_filter(info: Any) -> bool:
    """Whether a sink or a stream belongs to a loudness filter of a channel (see `audio.loudness`)."""
    return bool(getattr(info, "proplist", {}).get(LOUDNESS_PROPERTY))


def _boost_of(info: Any) -> str | None:
    """The device whose boost a node belongs to (see `audio.boost`), None for others."""
    return getattr(info, "proplist", {}).get(BOOST_PROPERTY) or None


def _hold_pid(sink: Any) -> int | None:
    """The process that loaded a hold sink (`HOLD_PID`), None for one without it (of an older version)."""
    pid = getattr(sink, "proplist", {}).get(HOLD_PID, "")
    return int(pid) if pid.isdigit() else None


def _pid_of(client: Any) -> int | None:
    """
    The process of a client of the sound server, as PipeWire checked it (`pipewire.sec.pid`, from the socket); None
    without it. Not what the client tells itself (`application.process.id`).
    """
    pid = getattr(client, "proplist", {}).get("pipewire.sec.pid", "")
    return int(pid) if pid.isdigit() else None


async def _own_nodes(
    pulse: Any, sinks: list[Any], sources: list[Any], sink_inputs: list[Any], source_outputs: list[Any]
) -> tuple[OwnNode, ...]:
    """
    The nodes of the daemon's filters and hold sinks (see `OwnNode`): `sources` without the monitors. The clients
    are asked for only when there is a filter: its node tells the id of its client in PipeWire (`client.id`), whose
    index in the PulseAudio interface is another number (`object.serial`). Without the clients (an error), the
    filters' processes are not known.
    """
    found: list[tuple[NodeKind, Direction, Any]] = []
    for direction, nodes in ((Direction.OUTPUT, sinks), (Direction.INPUT, sources)):
        for node in nodes:
            if node.name == HOLD_SINK and direction == Direction.OUTPUT:
                found.append((NodeKind.HOLD, direction, node))
            elif _is_filter(node):
                found.append((NodeKind.LOUDNESS, direction, node))
            elif _boost_of(node):
                found.append((NodeKind.BOOST, direction, node))
    clients: dict[str, Any] = {}
    if any(kind != NodeKind.HOLD for kind, _, _ in found):
        try:
            every = await pulse.client_list()
        except pulsectl.PulseError as e:
            _LOGGER.debug(f"the clients of the sound server: {describe(e)}")
            every = []
        clients = {
            object_id: client for client in every if (object_id := getattr(client, "proplist", {}).get("object.id"))
        }
    result: list[OwnNode] = []
    for kind, direction, node in found:
        properties = getattr(node, "proplist", {})
        if kind == NodeKind.HOLD:
            module = getattr(node, "owner_module", None)
            owner = module if isinstance(module, int) and module != PA_INVALID_INDEX else None
            result.append(OwnNode(kind, node.name, _hold_pid(node), index=node.index, module=owner))
            continue
        client_id = properties.get("client.id")
        client = clients.get(client_id) if client_id else None
        if direction == Direction.OUTPUT:
            streams = tuple(each.index for each in sink_inputs if getattr(each, "sink", None) == node.index)
        else:
            streams = tuple(each.index for each in source_outputs if getattr(each, "source", None) == node.index)
        result.append(
            OwnNode(
                kind,
                node.name,
                _pid_of(client) if client is not None else None,
                index=node.index,
                direction=direction,
                streams=streams,
                device=_boost_of(node),
            )
        )
    return tuple(result)


def _stays(info: Any) -> bool:
    """
    Whether a stream stays where it plays in a profile switch: the stream of a boost, or another one that must never
    play elsewhere (`node.dont-fallback`), e.g. of a filter in front of the output. Moved, it would play to the next
    output, past its filter.
    """
    properties = getattr(info, "proplist", {})
    return bool(properties.get(BOOST_PROPERTY)) or properties.get("node.dont-fallback") == "true"


def _decibels(info: Any) -> float | None:
    try:
        return float(getattr(info, "proplist", {}).get(BOOST_DECIBELS, ""))
    except ValueError:
        return None


def _boosted(device: Device, node: Any, cards: dict[int, str]) -> Device:
    """
    A device as its boost shows it: the volume, Mute, balance and node of the boost's sink or source (what
    applications play to or record from), the rest its own (its format is what goes out or comes in).
    """
    boost = _device(node, device.direction, cards)
    return replace(
        device,
        volume=boost.volume,
        muted=boost.muted,
        running=device.running or boost.running,
        balance=boost.balance,
        fraction=boost.fraction,
        channels=boost.channels,
        positions=boost.positions,
        serial=boost.serial,
        node=boost.node,
        boost=_decibels(node),
        boost_node=node.name,
    )


def _boosts(direction: Direction, nodes: list[Any], streams: list[Any], default: str | None) -> tuple[Boost, ...]:
    """
    The boosts of the devices of a direction that are there: `nodes` the sinks or sources, `streams` what plays to
    them or records them (their `sink` or `source` is the index of the node).
    """
    by_name = {node.name: node for node in nodes}

    def at(stream: Any) -> int | None:
        return getattr(stream, "sink" if direction == Direction.OUTPUT else "source", None)

    result: list[Boost] = []
    for node in nodes:
        device = _boost_of(node)
        raw = by_name.get(device) if device is not None else None
        if device is None or raw is None:
            continue
        result.append(
            Boost(
                direction=direction,
                device=device,
                node=node.name,
                volume=_percent(raw.volume),
                muted=bool(raw.mute),
                default=default == device,
                # the halves of virtual devices (filters, loopbacks) play where they were put; passive ones (meters)
                # stay with their device
                streams=tuple(
                    each.index
                    for each in streams
                    if at(each) == raw.index
                    and not _boost_of(each)
                    and not each.proplist.get("node.link-group")
                    and not _is_passive(each)
                ),
                boosted=tuple(each.index for each in streams if at(each) == node.index),
                filters=tuple(each.index for each in streams if at(each) == raw.index and _is_filter(each)),
            )
        )
    return tuple(result)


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


def _named(nodes: list[Any], name: str | None) -> Any:
    """The sink or source of the name, None for none."""
    return next((node for node in nodes if node.name == name), None) if name is not None else None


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
        *,
        clears_unmarked_holds: bool = False,
        alive: Callable[[int], bool] = alive,
        restores: Restores | None = None,
    ):
        self._factory = pulse_factory
        self._clears_unmarked_holds = clears_unmarked_holds
        """Whether a connection unloads a hold sink without `HOLD_PID` (of an older version): only the daemon does."""
        self._alive = alive
        self._client_name = client_name
        self._hide_streams: HideStreams = hide_streams
        """The streams that are no applications (`behavior.hide_streams`)."""
        self._wake: Callable[[], None] | None = None
        self._boosts: dict[tuple[Direction, str], str] = {}
        """
        The sink or source of the boost of each boosted device, from the last snapshot: the commands for the device go
        to it (see `audio.boost`).
        """
        """Takes a new snapshot, while connected; from any thread."""
        self._pulse: Any = None
        self._switching = asyncio.Lock()
        self._profiles: dict[str, str] = {}
        """The profile each card was asked for last: a switch asked for before it is skipped."""
        self._restores = restores if restores is not None else Restores()
        """The new streams that wait for their volume from WirePlumber (see `audio.restore`)."""
        self._recheck: asyncio.TimerHandle | None = None
        """The snapshot again when the next of them is taken as it is."""

    async def run(self, on_state: Callable[[AudioState], None]) -> None:
        was_connected = True
        while True:
            try:
                async with contextlib.AsyncExitStack() as stack:
                    connection = self._factory(self._client_name)
                    # closed also after a connect that timed out
                    stack.push_async_exit(connection)
                    pulse = Deadlines(await self._connect(connection))
                    await self._clear_hold(pulse)
                    self._pulse = pulse
                    _LOGGER.info("Connected to the sound server")
                    was_connected = True
                    await self._follow(pulse, on_state)
            except (*PULSE_ERRORS, OSError) as e:
                # a timeout is logged already (`timed_out()`)
                if was_connected and not isinstance(e, PulseTimeout):
                    _LOGGER.warning(
                        f"Lost the sound server ({describe(e)}), connecting again every {RECONNECT_DELAY:.0f}s"
                    )
                was_connected = False
            finally:
                self._pulse = None
            on_state(DISCONNECTED)
            await asyncio.sleep(RECONNECT_DELAY)

    @staticmethod
    async def _connect(connection: Any) -> Any:
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                return await connection.__aenter__()
        except TimeoutError:
            timed_out(SOUND_SERVER, "connecting", CONNECT_TIMEOUT)
            raise PulseTimeout(f"connecting got no answer within {CONNECT_TIMEOUT:g} s") from None

    def _left_behind(self, sink: Any) -> bool:
        """Whether a hold sink is one nobody switches with: of a process that ended, or of this one."""
        pid = _hold_pid(sink)
        if pid is None:
            return self._clears_unmarked_holds
        # this process: a switch whose connection was lost (a new one starts only on the new connection)
        return pid == os.getpid() or not self._alive(pid)

    async def _clear_hold(self, pulse: Any) -> None:
        """
        Unloads a hold sink that an earlier connection left (see `_left_behind()`): its profile switch got no answer,
        or the process ended in it. A module stays loaded when the client that loaded it goes.
        """
        try:
            for sink in await pulse.sink_list():
                module = getattr(sink, "owner_module", None)
                if (
                    sink.name == HOLD_SINK
                    and isinstance(module, int)
                    and module != PA_INVALID_INDEX
                    and self._left_behind(sink)
                ):
                    _LOGGER.info("Unloading the hold sink of a profile switch before")
                    await pulse.module_unload(module)
        except PulseTimeout:
            # the connection is lost before it was announced: no "Connected"
            raise
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"the hold sink of a profile switch before stays: {describe(e)}")

    def set_hide_streams(self, hide: HideStreams) -> None:
        """
        Hides other streams from now on: a new state follows at once. Safe from another thread (the mixer's window
        calls it from its own).
        """
        if hide != self._hide_streams:
            self._hide_streams = hide
            if (wake := self._wake) is not None:
                wake()

    async def _follow(self, pulse: Deadlines, on_state: Callable[[AudioState], None]) -> None:
        changed = asyncio.Event()
        loop = asyncio.get_running_loop()
        # a call that got no answer (a command too) wakes the loop below: it connects again
        pulse.on_lost = changed.set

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
        self._restores.changed = wake
        try:
            on_state(await self._snapshot(pulse))
            while True:
                await changed.wait()
                if pulse.lost:
                    raise PulseTimeout("a call got no answer")
                if listener.done():
                    listener.result()
                    raise pulsectl.PulseDisconnected("the event subscription ended")
                await asyncio.sleep(SETTLE_DELAY)
                changed.clear()
                on_state(await self._snapshot(pulse))
        finally:
            self._wake = None
            self._restores.changed = lambda: None
            if self._recheck is not None:
                self._recheck.cancel()
                self._recheck = None
            await self._restores.close()
            listener.cancel()
            with contextlib.suppress(asyncio.CancelledError, *PULSE_ERRORS):
                await listener

    async def _snapshot(self, pulse: Any) -> AudioState:
        state = await self.snapshot(pulse, self._hide_streams)
        loop = asyncio.get_running_loop()
        streams, due = self._restores.mark(state.streams, loop.time())
        state = replace(state, streams=streams)
        if self._recheck is not None:
            self._recheck.cancel()
            self._recheck = None
        if due is not None and self._wake is not None:
            self._recheck = loop.call_later(due, self._wake)
        self._boosts = {
            (device.direction, device.name): device.boost_node
            for device in (*state.outputs, *state.inputs)
            if device.boost_node is not None
        }
        return state

    def _target(self, direction: Direction, name: str, raw: bool = False) -> str:
        """The node a command for a device goes to: the sink or source of its boost, unless `raw`."""
        return name if raw else self._boosts.get((direction, name), name)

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
        # the sink or source of a boost is the device it boosts (the newest, should an old one still run)
        boost_sinks = {device: sink for sink in sinks if (device := _boost_of(sink)) is not None}
        boost_sources = {device: source for source in sources if (device := _boost_of(source)) is not None}
        sink_names = {sink.index: _boost_of(sink) or sink.name for sink in sinks}
        # what a capture records: an input, or the monitor of an output
        targets = {
            source.index: (sink_names[source.monitor_of_sink], Direction.OUTPUT)
            if _is_monitor(source)
            else (_boost_of(source) or source.name, Direction.INPUT)
            for source in sources
            if not _is_monitor(source) or source.monitor_of_sink in sink_names
        }
        streams = tuple(
            _stream(sink_input, sink_names)
            for sink_input in sink_inputs
            # the loudness filters are filter chains too: they stay apart, as `filters`; the stream of a boost is no
            # application, whatever `hide_streams` says
            if not _boost_of(sink_input) and (_is_filter(sink_input) or not _is_hidden(sink_input, hide_streams))
        )
        outputs = [
            _device(sink, Direction.OUTPUT, card_names)
            for sink in sinks
            # the sinks of the loudness filters and of the boosts are no outputs of yours
            if not _is_filter(sink) and not _boost_of(sink) and sink.name != HOLD_SINK
        ]
        # the monitors of the outputs are sources too, they are not inputs
        inputs = [
            _device(source, Direction.INPUT, card_names)
            for source in sources
            if not _is_monitor(source) and not _boost_of(source)
        ]
        default_output = server.default_sink_name or None
        default_input = server.default_source_name or None
        return AudioState(
            outputs=tuple(
                _boosted(device, boost_sinks[device.name], card_names) if device.name in boost_sinks else device
                for device in outputs
            ),
            inputs=tuple(
                _boosted(device, boost_sources[device.name], card_names) if device.name in boost_sources else device
                for device in inputs
            ),
            streams=tuple(stream for stream in streams if stream.loudness is None),
            filters=tuple(stream for stream in streams if stream.loudness is not None),
            captures=tuple(
                _capture(output, targets)
                for output in source_outputs
                # the recording of a boost is none, whatever `hide_streams` says
                if not _is_passive(output) and not _boost_of(output) and not _is_hidden(output, hide_streams)
            ),
            cards=tuple(_card(card) for card in cards),
            default_output=_boost_of(_named(sinks, default_output)) or default_output,
            default_input=_boost_of(_named(sources, default_input)) or default_input,
            boosts=(
                *_boosts(Direction.OUTPUT, sinks, sink_inputs, default_output),
                *_boosts(Direction.INPUT, sources, source_outputs, default_input),
            ),
            nodes=await _own_nodes(
                pulse, sinks, [source for source in sources if not _is_monitor(source)], sink_inputs, source_outputs
            ),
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
            raise AudioCommandError(f"no {direction} {name!r}: {describe(e)}") from e

    async def _stream_info(self, index: int) -> Any:
        try:
            return await self._connected().sink_input_info(index)
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no stream #{index}: {describe(e)}") from e

    async def _call(self, what: str, call: Any) -> None:
        try:
            await call
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"{what} failed: {describe(e)}") from e

    async def set_device_volume(self, direction: Direction, name: str, percent: int, *, raw: bool = False) -> None:
        info = await self._device_info(direction, self._target(direction, name, raw))
        volume = Volume(scaled_volume(list(info.volume.values), percent))
        await self._call(f"setting the volume of {name}", self._connected().volume_set(info, volume))

    async def set_device_mute(self, direction: Direction, name: str, muted: bool, *, raw: bool = False) -> None:
        info = await self._device_info(direction, self._target(direction, name, raw))
        await self._call(f"muting {name}", self._connected().mute(info, muted))

    async def set_device_balance(self, direction: Direction, name: str, balance: float) -> None:
        info = await self._device_info(direction, self._target(direction, name))
        volume = Volume(balanced_volume(info, balance))
        await self._call(f"setting the balance of {name}", self._connected().volume_set(info, volume))

    async def set_default(self, direction: Direction, name: str, *, raw: bool = False) -> None:
        # after a profile switch that runs: a default set during its hold pulls the streams off the hold sink
        async with self._switching:
            info = await self._device_info(direction, self._target(direction, name, raw))
            _LOGGER.debug(f"default: {name}")
            await self._call(f"making {name} the default", self._connected().default_set(info))

    async def set_stream_balance(self, index: int, balance: float) -> None:
        info = await self._stream_info(index)
        volume = Volume(balanced_volume(info, balance))
        await self._call(f"setting the balance of stream #{index}", self._connected().volume_set(info, volume))

    async def set_card_profile(self, card: str, profile: str, muted: bool | None = None) -> None:
        self._profiles[card] = profile
        # every call has its deadline (`Deadlines`), so no switch holds the lock for long; an exception or a
        # cancellation anywhere releases it
        async with self._switching:
            if self._profiles.get(card) != profile:
                _LOGGER.debug(f"{card} to {profile}: skipped, another profile was asked for since")
                return
            # the connection now: it may have been made again while this switch waited
            pulse = self._connected()
            # inside the lock: a switch before this one may have changed the card
            try:
                info = await pulse.get_card_by_name(card)
                before = {s.index for s in await pulse.sink_list() if s.card == info.index}
            except PULSE_ERRORS as e:
                raise AudioCommandError(f"no card {card!r}: {describe(e)}") from e
            if info.profile_active.name == profile:
                _LOGGER.debug(f"{card} to {profile}: skipped, it is in it")
                return
            hold = await self._hold_default(pulse, info)
            _LOGGER.debug(f"{card} to {profile}, hold: {hold is not None}, sinks before: {sorted(before)}")
            switched = False
            try:
                if hold is not None:
                    await asyncio.sleep(HOLD_SETTLE)
                await self._call(f"switching {card} to {profile}", pulse.card_profile_set(info, profile))
                switched = True
            finally:
                if hold is not None:
                    # a real output is the default before the hold sink goes, also after a failed switch
                    try:
                        await self._leave_hold(pulse, info, before if switched else set(), muted if switched else None)
                        if not pulse.lost:
                            # a connection that hangs moved no stream
                            await asyncio.sleep(HOLD_SETTLE)
                    finally:
                        await self._unload_hold(pulse, hold)

    async def _hold_default(self, pulse: Any, card: Any) -> int | None:
        """
        Loads the hold sink, makes it the default and moves the streams of the card's outputs to it, when the default
        output is one of the card: a browser pauses when the sink at the end of its streams goes away, e.g. the one
        the loudness filter it plays to plays to. Returns the module, None without a hold.

        The sink of the boost of an output of the card counts as the card's (`audio.boost`). It doesn't go away (it
        lingers), so nothing would pause, but its streams would stay on it, playing nowhere, and so would a default of
        it: the hold carries them to the new output like those of the card's own outputs.
        """
        try:
            server = await pulse.server_info()
            sinks = await pulse.sink_list()
            own = {s.name for s in sinks if s.card == card.index}
            of_card = [s for s in sinks if s.name in own or _boost_of(s) in own]
            if not any(s.name == server.default_sink_name for s in of_card):
                return None
            module = await pulse.module_load(
                "module-null-sink",
                # quoted: one argument with two properties
                f'sink_name={HOLD_SINK} sink_properties="device.description={HOLD_SINK} {HOLD_PID}={os.getpid()}"',
            )
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"no hold sink for the switch of {card.name}: {describe(e)}")
            return None
        try:
            hold = await pulse.get_sink_by_name(HOLD_SINK)
            await pulse.default_set(hold)
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"the hold sink can't be the default: {describe(e)}")
            await self._unload_hold(pulse, module)
            return None
        try:
            await self._move_streams(pulse, {s.index for s in of_card}, hold)
        except BaseException:
            # cancelled: the switch never gets the module to unload
            await self._unload_hold(pulse, module)
            raise
        return module

    @staticmethod
    async def _move_streams(pulse: Any, sinks: set[int], target: Any) -> None:
        """
        Moves the streams that play to one of `sinks` to `target`; a stream that can't move stays, and so does one
        that must stay (`_stays()`).
        """
        try:
            streams = [s for s in await pulse.sink_input_list() if s.sink in sinks and not _stays(s)]
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"no streams to move to {target.name}: {describe(e)}")
            return
        for stream in streams:
            try:
                await pulse.sink_input_move(stream.index, target.index)
            except PULSE_ERRORS as e:
                _LOGGER.warning(f"stream #{stream.index} stays where it is: {describe(e)}")

    async def _leave_hold(self, pulse: Any, card: Any, old: set[int], muted: bool | None = None) -> None:
        """
        Makes a real output the default again, the new one of the card, else any, and moves the streams of the hold
        sink to it, before the hold sink goes. The sinks in `old` (of the profile before) don't count as new: right
        after a switch the sound server may still list them. An output with a boost is the sink of its boost: the
        output itself would bypass it, and the moves would pin the streams there. It is muted or unmuted (`muted`)
        before it gets them.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + HOLD_TIMEOUT
        target = None
        boosts: dict[str, Any] = {}
        while True:
            try:
                every = await pulse.sink_list()
            except PULSE_ERRORS as e:
                _LOGGER.warning(f"no sinks to leave the hold sink for: {describe(e)}")
                return
            boosts = {device: s for s in every if (device := _boost_of(s)) is not None}
            sinks = [s for s in every if s.name != HOLD_SINK and not _is_filter(s) and not _boost_of(s)]
            target = next((s for s in sinks if s.card == card.index and s.index not in old), None)
            if target is not None or loop.time() >= deadline:
                break
            await asyncio.sleep(HOLD_POLL)
        # a profile that kept its sink, or a card without one now
        target = target or next((s for s in sinks if s.card == card.index), None) or (sinks[0] if sinks else None)
        if target is None:
            return
        target = boosts.get(target.name, target)
        _LOGGER.debug(f"leaving the hold for {target.name}")
        if muted is not None:
            try:
                await pulse.mute(target, muted)
            except PULSE_ERRORS as e:
                _LOGGER.warning(f"{target.name} can't be {'muted' if muted else 'unmuted'}: {describe(e)}")
        try:
            await pulse.default_set(target)
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"{target.name} can't be the default: {describe(e)}")
        try:
            hold = await pulse.get_sink_by_name(HOLD_SINK)
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"the hold sink is gone: {describe(e)}")
            return
        await self._move_streams(pulse, {hold.index}, target)

    @staticmethod
    async def _unload_hold(pulse: Any, module: int) -> None:
        try:
            await pulse.module_unload(module)
        except PULSE_ERRORS as e:
            _LOGGER.warning(f"the hold sink stays: {describe(e)}")

    async def move_to_node(self, direction: Direction, index: int, node: int) -> None:
        pulse = self._connected()
        move = pulse.sink_input_move if direction == Direction.OUTPUT else pulse.source_output_move
        await self._call(f"moving #{index} to node #{node}", move(index, node))

    async def unload_module(self, index: int) -> None:
        await self._call(f"unloading module #{index}", self._connected().module_unload(index))

    async def set_stream_volume(self, index: int, percent: int) -> None:
        info = await self._stream_info(index)
        volume = Volume(scaled_volume(list(info.volume.values), percent))
        await self._call(f"setting the volume of stream #{index}", self._connected().volume_set(info, volume))

    async def set_stream_mute(self, index: int, muted: bool) -> None:
        info = await self._stream_info(index)
        await self._call(f"muting stream #{index}", self._connected().mute(info, muted))

    async def move_stream(self, index: int, sink: str, *, raw: bool = False) -> None:
        pulse = self._connected()
        try:
            target = await pulse.get_sink_by_name(self._target(Direction.OUTPUT, sink, raw))
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no output {sink!r}: {describe(e)}") from e
        await self._call(f"moving stream #{index} to {sink}", pulse.sink_input_move(index, target.index))

    # -- commands of the mixer (the GUI) --------------------------------------------------------------------------

    async def set_device_port(self, direction: Direction, name: str, port: str) -> None:
        info = await self._device_info(direction, name)
        await self._call(f"switching {name} to the port {port}", self._connected().port_set(info, port))

    async def _capture_info(self, index: int) -> Any:
        try:
            return await self._connected().source_output_info(index)
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no recording #{index}: {describe(e)}") from e

    async def set_capture_volume(self, index: int, percent: int) -> None:
        info = await self._capture_info(index)
        volume = Volume(scaled_volume(list(info.volume.values), percent))
        await self._call(
            f"setting the volume of recording #{index}", self._connected().source_output_volume_set(index, volume)
        )

    async def set_capture_mute(self, index: int, muted: bool) -> None:
        await self._call(f"muting recording #{index}", self._connected().source_output_mute(index, muted))

    async def move_capture(self, index: int, source: str, *, raw: bool = False) -> None:
        pulse = self._connected()
        try:
            target = await pulse.get_source_by_name(self._target(Direction.INPUT, source, raw))
        except PULSE_ERRORS as e:
            raise AudioCommandError(f"no input {source!r}: {describe(e)}") from e
        await self._call(f"moving recording #{index} to {source}", pulse.source_output_move(index, target.index))

    # -- volumes per channel (the mixer, unlocked) -----------------------------------------------------------------

    async def set_device_channels(self, direction: Direction, name: str, values: tuple[float, ...]) -> None:
        """The volume of each channel, 1.0 is 100 %, in the order of `Device.positions`."""
        info = await self._device_info(direction, self._target(direction, name))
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
        raise SoundServerError(f"can't reach the sound server (is pipewire-pulse running?): {describe(e)}") from e
