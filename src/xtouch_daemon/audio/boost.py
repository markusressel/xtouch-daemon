"""
The boost of an output or an input (`[boost]`): a filter that makes it louder by a number of decibels, with a limiter
that keeps the peaks below full scale. For speakers whose own volume is low, or a quiet microphone: 100 % is then loud
enough, without the software volume above 100 % that clips.

A boost is a `pipewire -c <file>` of its own with a filter-chain (`audio.filters`, like the loudness filters): a gain
per channel and the Compressor of LSP Plugins (`lsp-plugins-lv2`) as a peak limiter. For an output it is a sink
(`node_name()`) the streams play to, and a stream that plays the result to the output; for an input a stream that
records the input and a source (`node_name()`) the applications record from. `PROPERTY` marks both nodes with the node
name of the device, so the snapshot of the sound server (`PulseBackend.snapshot`) shows one device by its own name, with
the volume, Mute and balance of the boost's sink or source, and sends the commands for the device to it. The device
itself stays at 100 % and unmuted: `audio.reconcile` sets it back when something else changed it.

The stream of a boost lingers (`node.linger`): when the device goes away (its card in another profile, Bluetooth
headphones switched off), WirePlumber would otherwise destroy the stream, and the boost would play nowhere while its
process runs on. Lingering, it waits unlinked and links again when the device comes back; `node.dont-fallback` keeps
it from another device meanwhile. A boost starts when its device is first there and runs until the configuration no
longer wants it, also while the device is gone: its sink must be there the moment the output comes back, so a switch
of the card's profile can move the streams to it (`PulseBackend._leave_hold`). The stream of an input's boost is
passive: the microphone sleeps while nobody records the boost.

PulseAudio's volume is cubic: a boost of G dB at a volume v sounds like the device itself at v * 10^(G/60)
(`volume_factor()`). When a boost starts while the device itself is not at 100 %, the boost gets the volume of the
device divided by that, and the device goes to 100 %: nothing jumps. A device above 100 % goes to 100 % already before
its boost starts, and a boost that ends hands the volume back in the order that never plays louder for a moment: a
change of the volume and a move of the streams can't happen at once, so each passes through quieter (`_lower()`,
`_release()`). When a boost ends, the device gets the volume of
the boost times that, becomes the default if the boost was, and gets its streams back before the process ends (a sink
that goes away under a browser's stream pauses it, a stream that moves does not). WirePlumber restores the volume of
the boost by its node name when it comes back (a restart of the daemon or of PipeWire); the device itself is at 100 %
then, so no handover is due and the restored volume stays.

A change of the decibels of a running boost sets its gain by `pw-cli`, without a restart: nothing drops out. Its sink
or source keeps telling the decibels it started with (`DECIBELS`): a node's properties are its process's.

A boost whose process outlived the daemon (a crash, see `audio.filters`) is adopted by the next daemon when its
configuration is the same: it took the volume already, so no second handover divides it. One with another
configuration is ended by `audio.reconcile` once the new one runs, like such a loudness filter; until then the
snapshot takes the newest boost of a device.
"""

import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

from xtouch_daemon.audio.backend import AudioBackend, AudioCommandError
from xtouch_daemon.audio.filters import STAY_LOADED, Filters, Launcher
from xtouch_daemon.audio.loudness import plugin_installed
from xtouch_daemon.audio.model import AudioState, Boost, Direction, device_matches
from xtouch_daemon.config.boost import BoostConfig
from xtouch_daemon.system.tasks import Supervisor

_LOGGER = logging.getLogger(__name__)

PROPERTY = "xtouch.boost"
"""The property of both nodes of a boost: the node name of the device it boosts."""
DECIBELS = "xtouch.boost.db"
"""The property of the sink or source of a boost: the decibels it started with."""
PLUGINS = {1: "http://lsp-plug.in/plugins/lv2/compressor_mono", 2: "http://lsp-plug.in/plugins/lv2/compressor_stereo"}
"""The Compressor of LSP Plugins, by the number of channels."""
PLUGIN_FILE = Path("lsp-plugins.lv2") / "compressor_stereo.ttl"
CEILING = -1.0
"""Decibels below full scale the limiter keeps the peaks at."""
LIMITER: dict[str, float] = {
    "cm": 0,  # downward
    "scm": 0,  # the peak of the sidechain
    "sla": 5,  # lookahead, ms
    "al": 10 ** (CEILING / 20),
    "cr": 100,
    "at": 0.1,
    "rt": 150,
}
"""
The controls of the Compressor as a peak limiter. Not LSP's Limiter: its automatic level regulation pulled the level
about 10 dB below its threshold.
"""
STEREO_LIMITER = {"scs": 5}
"""
What the stereo Compressor has on top: its sidechain is the louder channel (the default, Middle, finds a peak on one
side 6 dB low).
"""
LAYOUTS: dict[tuple[str, ...], tuple[str, ...]] = {
    ("mono",): ("MONO",),
    ("front-left", "front-right"): ("FL", "FR"),
}
"""
The channels a boost is for (as PulseAudio names them), and as PipeWire names them: other layouts get no boost, so
no up- or downmix happens.
"""
GAINS = {1: ("gain",), 2: ("gain_l", "gain_r")}
"""The gain nodes of the graph, by the number of channels."""
PORTS = {1: (("in",), ("out",)), 2: (("in_l", "in_r"), ("out_l", "out_r"))}
"""The input and output ports of the Compressor, by the number of channels."""
FULL = 100
"""The volume, in percent, the device itself is held at."""


def compressor_installed() -> bool:
    """Whether the Compressor of LSP Plugins is there."""
    return plugin_installed(file=PLUGIN_FILE)


def node_name(device: str) -> str:
    """The node name of the sink (of an output) or source (of an input) of the boost of a device."""
    return "xtouch_boost_" + re.sub(r"[^A-Za-z0-9_]", "_", device)


def volume_factor(decibels: float) -> float:
    """How much louder a boost makes a volume, on PulseAudio's cubic volume scale."""
    return 10 ** (decibels / 60)


def decibels_text(decibels: float) -> str:
    """E.g. `+10 dB`."""
    return f"{decibels:+g} dB"


def boostable(positions: tuple[str, ...]) -> bool:
    """Whether a device has channels a boost is for (`LAYOUTS`)."""
    return positions in LAYOUTS


def matching(keys: Iterable[str], name: str, description: str) -> list[str]:
    """
    The keys of `[boost.outputs]` or `[boost.inputs]` that name a device (like `device` of a channel, by node name or
    description, with wildcards), the one that wins first: its node name, else the first in the file.
    """
    found = [key for key in keys if device_matches(name, description, key)]
    return sorted(found, key=lambda key: key != name)


class Wanted(NamedTuple):
    """A boost the configuration wants: its decibels, the description and the channels of the device."""

    decibels: float
    description: str
    positions: tuple[str, ...] = ("front-left", "front-right")


type Key = tuple[Direction, str]
"""A boost by its device: an output or an input, and its node name."""


def wanted(config: BoostConfig, state: AudioState, before: Mapping[Key, Wanted], warned: set[Key]) -> dict[Key, Wanted]:
    """
    The boosts `[boost]` wants: of each output and input that is there, or was there since the configuration came
    (`before`: an output whose card is in another profile keeps its boost). Of several keys of a device, the one of
    `matching()` wins; 0 is none. A device that is neither mono nor stereo gets none. The log warns of both once per
    device (`warned` keeps them).
    """

    def decibels(key: Key, description: str) -> float | None:
        direction, name = key
        keys = config.outputs if direction == Direction.OUTPUT else config.inputs
        found = matching(keys, name, description)
        if not found:
            return None
        # its own node name names it on purpose (the mixer writes one where a wildcard has it too)
        if len(found) > 1 and found[0] != name and key not in warned:
            warned.add(key)
            _LOGGER.warning(f"boost of {name}: {', '.join(found)} match it, {found[0]} wins")
        return keys[found[0]] or None

    result: dict[Key, Wanted] = {}
    for key, was in before.items():
        if (value := decibels(key, was.description)) is not None:
            result[key] = was._replace(decibels=value)
    for device in (*state.outputs, *state.inputs):
        key = (device.direction, device.name)
        if key in result or (value := decibels(key, device.description)) is None:
            continue
        if not boostable(device.positions):
            if key not in warned:
                warned.add(key)
                _LOGGER.warning(f"boost of {device.name}: only for mono and stereo, it has {device.positions}")
            continue
        result[key] = Wanted(value, device.description, device.positions)
    return result


def filter_config(direction: Direction, device: str, wanted: Wanted) -> str:
    """The configuration of the `pipewire` that runs the boost of a device (SPA-JSON, of which JSON is a part)."""
    name = node_name(device)
    channels = len(wanted.positions)
    gain = {"Mult": 10 ** (wanted.decibels / 20), "Add": 0.0}
    gains = GAINS[channels]
    inputs, outputs = PORTS[channels]
    marks: dict[str, Any] = {PROPERTY: device, **STAY_LOADED}
    # the sink or source the applications see, and the stream at the device
    shown: dict[str, Any] = {
        "node.name": name,
        "node.description": wanted.description,
        "media.class": "Audio/Sink" if direction == Direction.OUTPUT else "Audio/Source",
        **marks,
        DECIBELS: str(wanted.decibels),
    }
    stream: dict[str, Any] = {
        "node.name": f"{name}_{'out' if direction == Direction.OUTPUT else 'in'}",
        "target.object": device,
        # never another device (your headphones) while the device is gone
        "node.dont-fallback": True,
        # stays while the device is gone, and links again when it is back
        "node.linger": True,
        "stream.dont-remix": True,
        **marks,
    }
    if direction == Direction.OUTPUT:
        shown["node.passive"] = True
    else:
        # the microphone sleeps while nobody records the boost
        stream["node.passive"] = True
    modules = [
        {"name": "libpipewire-module-rt", "args": {}, "flags": ["ifexists", "nofail"]},
        {"name": "libpipewire-module-protocol-native"},
        {"name": "libpipewire-module-client-node"},
        {"name": "libpipewire-module-adapter"},
        {
            "name": "libpipewire-module-filter-chain",
            "args": {
                "node.description": wanted.description,
                "media.name": wanted.description,
                "filter.graph": {
                    "nodes": [
                        *({"type": "builtin", "name": each, "label": "linear", "control": gain} for each in gains),
                        {
                            "type": "lv2",
                            "name": "limiter",
                            "plugin": PLUGINS[channels],
                            "control": {**LIMITER, **(STEREO_LIMITER if channels == 2 else {})},
                        },
                    ],
                    "links": [
                        {"output": f"{each}:Out", "input": f"limiter:{port}"}
                        for each, port in zip(gains, inputs, strict=True)
                    ],
                    "inputs": [f"{each}:In" for each in gains],
                    "outputs": [f"limiter:{port}" for port in outputs],
                },
                "audio.channels": channels,
                "audio.position": list(LAYOUTS[wanted.positions]),
                "capture.props": shown if direction == Direction.OUTPUT else stream,
                "playback.props": stream if direction == Direction.OUTPUT else shown,
            },
        },
    ]
    return "\n".join(
        [
            f"context.properties = {json.dumps({'log.level': 0})}",
            "context.spa-libs = "
            + json.dumps(
                {"audio.convert.*": "audioconvert/libspa-audioconvert", "support.*": "support/libspa-support"}
            ),
            f"context.modules = {json.dumps(modules, indent=2)}",
            "",
        ]
    )


class Boosts(Filters[Key]):
    """
    The boosts the configuration wants (`want()`, by device), each a `pipewire` in `directory` (where its configuration
    is written, see `audio.filters`). `update()` tells it the state of the sound server: a boost that came takes the
    volume of its device (`settled()` then has it, and `audio.reconcile` holds the device at 100 %, makes the boost
    the default instead of the device, and moves what plays to it to the boost). `close()` ends them all, their
    streams moved back first.
    """

    def __init__(
        self,
        directory: Path,
        backend: AudioBackend,
        pipewire: str = "pipewire",
        pw_cli: str = "pw-cli",
        installed: Callable[[], bool] = compressor_installed,
        supervisor: Supervisor | None = None,
        launcher: Launcher | None = None,
    ) -> None:
        super().__init__(
            directory,
            backend,
            pipewire=pipewire,
            pw_cli=pw_cli,
            installed=installed,
            supervisor=supervisor,
            launcher=launcher,
        )
        self._wanted: dict[Key, Wanted] = {}
        self._seen: set[Key] = set()
        """The boosts the sound server had since they started: their handover is done, or underway."""
        self._busy: set[Key] = set()
        """The boosts something is done to now: the handover, or their end."""
        self._lowered: dict[Key, int] = {}
        """
        The devices set to 100 % before their boost started, with the volume they had: the handover gives it to the
        boost (see `_lower()`).
        """
        self._unlowered: set[Key] = set()
        """The boosts that started before a state told the volume of their device: `_lower()` once one does."""
        self.on_settled: Callable[[], None] = lambda: None
        """Called when a boost took the volume of its device: `settled()` has one more."""

    def want(self, boosts: Mapping[Key, Wanted]) -> None:
        """
        Runs a boost for each of the devices and ends the others. A running boost whose decibels changed takes them at
        once, by `pw-cli`: nothing drops out. Without the plugin, none: a warning says so once.
        """
        if self._closing:
            return
        if not self._usable(
            boosts,
            lambda: (
                f"boost of {', '.join(device for _, device in boosts)}: the Compressor of LSP Plugins is not "
                "installed (lsp-plugins-lv2): they play without it"
            ),
        ):
            boosts = {}
        for key in [key for key in self._running if key not in boosts]:
            self._stop(key)
        for key, wanted in boosts.items():
            before = self._wanted.get(key)
            self._wanted[key] = wanted
            if key not in self._running:
                _LOGGER.info(f"boost of {key[1]}: {decibels_text(wanted.decibels)}")
                self._unlowered.add(key)
                self._lower(key)
                self._launch(key)
            elif before is not None and before.decibels != wanted.decibels:
                _LOGGER.info(f"boost of {key[1]}: {decibels_text(wanted.decibels)}")
                self._start(self._set_gain(key), f"set the boost of {key[1]}")

    def runs(self, direction: Direction, device: str) -> bool:
        return self.is_running((direction, device))

    def decibels(self, direction: Direction, device: str) -> float | None:
        """The decibels of the boost of the device that runs, None without one."""
        key = (direction, device)
        return self._wanted[key].decibels if key in self._running else None

    def settled(self) -> frozenset[Key]:
        """The boosts that took the volume of their device, and that nothing is done to now."""
        return frozenset(key for key in self._seen if key in self._running and key not in self._busy)

    def update(self, state: AudioState) -> None:
        super().update(state)
        # at the start of the daemon the boosts start before the first state
        for key in list(self._unlowered):
            self._lower(key)
        for boost in state.boosts:
            key = (boost.direction, boost.device)
            # one that may be adopted (`_fresh`) took the volume already, with the daemon before
            if key in self._running and key not in self._busy and key not in self._seen and key not in self._fresh:
                if not self._own_boost_in(state, key):
                    continue
                self._busy.add(key)
                self._start(self._hand_over(key, boost), f"hand over to the boost of {boost.device}")

    def _own_boost_in(self, state: AudioState, key: Key) -> bool:
        """
        Whether the sound server has the node of the boost that the daemon runs: not just one of a daemon before that
        ends now, whose volume would be taken for its own. A node without its process told counts.
        """
        name, ours = node_name(key[1]), self.pids()
        nodes = [node for node in state.nodes if node.name == name and node.direction == key[0]]
        return any(node.pid in ours for node in nodes) or all(node.pid is None for node in nodes)

    def _lower(self, key: Key) -> None:
        """
        A device above 100 % goes to 100 % before its boost starts. Applications may play to the boost the moment it is
        there (WirePlumber moves them to a default it remembers), and through the boost into the device above 100 %
        they would play louder for a moment, until the handover. At 100 % they play quieter for that moment instead.
        A device at or below 100 % stays: through the boost into it, they play quieter already.
        """
        device = self.state.device(*key)
        running = self.state.boost_of(*key) is not None
        if not running and device is None:
            # not known yet (no state yet, or the device is away): a later state tells
            return
        self._unlowered.discard(key)
        if running or device is None or device.volume <= FULL:
            # the boost runs already (of a daemon before, it took the volume), or nothing to lower
            return
        self._lowered[key] = device.volume
        _LOGGER.info(f"boost of {key[1]}: the device itself to {FULL}% before the boost starts, from {device.volume}%")
        self._start(self._set_full(key), f"the device itself to {FULL}% before its boost")

    async def _set_full(self, key: Key) -> None:
        try:
            await self.backend.set_device_volume(key[0], key[1], FULL, raw=True)
        except AudioCommandError as e:
            self._lowered.pop(key, None)
            _LOGGER.warning(f"boost of {key[1]}: {e}")

    async def _hand_over(self, key: Key, boost: Boost) -> None:
        """
        The volume and Mute of the device itself go to the boost (`volume_factor()`), the first time its sink or source
        is there: nothing jumps when the device goes to 100 % (`audio.reconcile`).
        """
        direction, device = key
        try:
            self._seen.add(key)
            # the volume it had before it went to 100 % for the start of its boost
            before = self._lowered.pop(key, boost.volume)
            if before != FULL or boost.muted:
                volume = round(before / volume_factor(self._wanted[key].decibels))
                _LOGGER.info(f"boost of {device}: its volume {before}% is {volume}% with the boost")
                await self.backend.set_device_volume(direction, device, volume)
                if boost.muted:
                    await self.backend.set_device_mute(direction, device, True)
        except AudioCommandError as e:
            _LOGGER.warning(f"boost of {device}: {e}")
        finally:
            self._busy.discard(key)
        self.on_settled()

    async def _move(self, direction: Direction, index: int, device: str, raw: bool) -> None:
        if direction == Direction.OUTPUT:
            await self.backend.move_stream(index, device, raw=raw)
        else:
            await self.backend.move_capture(index, device, raw=raw)

    def _name(self, key: Key) -> str:
        return f"boost of {key[1]}"

    def _component(self, key: Key) -> str:
        return f"boost of {key[1]}"

    def _path(self, key: Key) -> Path:
        return self.directory / f"{node_name(key[1])}.conf"

    def _is_file(self, name: str) -> bool:
        return name.startswith("xtouch_boost_") and name.endswith(".conf")

    def _node_name(self, key: Key) -> str:
        return node_name(key[1])

    def _adopted(self, key: Key) -> None:
        # settled: the daemon before handed the volume over, a second handover would divide it again
        self._seen.add(key)
        self.on_settled()

    def _config(self, key: Key) -> str:
        return filter_config(*key, self._wanted[key])

    async def _set_gain(self, key: Key) -> None:
        """Sets the gain of the running boost, by `pw-cli`."""
        wanted = self._wanted[key]
        factor = 10 ** (wanted.decibels / 20)
        pairs = " ".join(f'"{each}:Mult" {factor}' for each in GAINS[len(wanted.positions)])
        await self._set_params(key, node_name(key[1]), pairs)

    def _ending(self, key: Key) -> None:
        # no handover any more, nor holding the device: it gets the volume now
        self._busy.add(key)

    def _ended(self, key: Key) -> None:
        self._busy.discard(key)
        self._lowered.pop(key, None)
        self._unlowered.discard(key)
        self._seen.discard(key)

    async def _release(self, key: Key) -> bool:
        """
        The volume and Mute of the boost to the device itself (`volume_factor()`), the default too, and the streams of
        the boost back to the device: nothing jumps, nothing pauses. Whether it moved any.

        In the order that is never louder for a moment: below 100 % the volume first (through the boost into the
        quieter device, they play quieter), then the streams; at 100 % or above the streams first (to the device at
        100 %, they play quieter), then the volume, once the state shows that they left the boost.
        """
        direction, name = key
        state = self.state
        boost = state.boost_of(direction, name)
        device = state.device(direction, name)
        if boost is None or device is None:
            return False
        fraction = device.fraction if device.fraction is not None else device.volume / 100
        volume = round(fraction * 100 * volume_factor(self._wanted[key].decibels))
        _LOGGER.info(f"boost of {name}: ends, its volume {device.volume}% is {volume}% without it")

        async def take_volume() -> None:
            try:
                await self.backend.set_device_volume(direction, name, volume, raw=True)
                if device.muted != boost.muted:
                    await self.backend.set_device_mute(direction, name, device.muted, raw=True)
            except AudioCommandError as e:
                _LOGGER.warning(f"boost of {name}: {e}")

        # a Mute first too: the streams come to the device muted
        if volume < FULL or device.muted:
            await take_volume()
        try:
            if state.default_name(direction) == name and not boost.default:
                await self.backend.set_default(direction, name, raw=True)
        except AudioCommandError as e:
            _LOGGER.warning(f"boost of {name}: {e}")
        moved = False
        for index in boost.boosted:
            try:
                await self._move(direction, index, name, raw=True)
                moved = True
            except AudioCommandError as e:
                _LOGGER.warning(f"boost of {name}: #{index} stays on the boost: {e}")
        if volume >= FULL and not device.muted:
            # the sound server takes a move before it links the stream to the device (about 30 ms later, measured):
            # through the boost into the louder device meanwhile, it would play louder
            if moved and not await self._until_left(key):
                # waited long enough: no second wait for them (`_left()`)
                moved = False
            await take_volume()
        return moved

    def _occupied(self, key: Key) -> bool:
        boost = self.state.boost_of(*key)
        return boost is not None and bool(boost.boosted)
