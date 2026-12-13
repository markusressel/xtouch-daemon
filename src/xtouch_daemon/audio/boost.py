"""
The boost of an output or an input (`[boost]`): a filter that makes it louder by a number of decibels, with a limiter
that keeps the peaks below full scale. For speakers whose own volume is low, or a quiet microphone: 100 % is then loud
enough, without the software volume above 100 % that clips.

A boost is a `pipewire -c <file>` of its own with a filter-chain (like the loudness filters, `audio.loudness`): a gain
per channel and the Compressor of LSP Plugins (`lsp-plugins-lv2`) as a peak limiter. For an output it is a sink
(`node_name()`) the streams play to, and a stream that plays the result to the output; for an input a stream that
records the input and a source (`node_name()`) the applications record from. `PROPERTY` marks both nodes with the node
name of the device, so the snapshot of the sound server (`PulseBackend.snapshot`) shows one device by its own name, with
the volume, Mute and balance of the boost's sink or source, and sends the commands for the device to it. The device
itself stays at 100 % and unmuted: `Boosts` sets it back when something else changed it.

The stream of a boost lingers (`node.linger`): when the device goes away (its card in another profile, Bluetooth
headphones switched off), WirePlumber would otherwise destroy the stream, and the boost would play nowhere while its
process runs on. Lingering, it waits unlinked and links again when the device comes back; `node.dont-fallback` keeps
it from another device meanwhile. A boost starts when its device is first there and runs until the configuration no
longer wants it, also while the device is gone: its sink must be there the moment the output comes back, so a switch
of the card's profile can move the streams to it (`PulseBackend._leave_hold`). The stream of an input's boost is
passive: the microphone sleeps while nobody records the boost.

PulseAudio's volume is cubic: a boost of G dB at a volume v sounds like the device itself at v * 10^(G/60)
(`volume_factor()`). When a boost starts while the device itself is not at 100 %, the boost gets the volume of the
device divided by that, and the device goes to 100 %: nothing jumps. When a boost ends, the device gets the volume of
the boost times that, becomes the default if the boost was, and gets its streams back before the process ends (a sink
that goes away under a browser's stream pauses it, a stream that moves does not). WirePlumber restores the volume of
the boost by its node name when it comes back (a restart of the daemon or of PipeWire); the device itself is at 100 %
then, so no handover is due and the restored volume stays.

A change of the decibels of a running boost sets its gain by `pw-cli`, without a restart: nothing drops out. Its sink
or source keeps telling the decibels it started with (`DECIBELS`): a node's properties are its process's.

A boost whose process outlived the daemon (killed without its end, not under systemd, which ends them with it) is
left alone, like the loudness filters: the snapshot takes the newest boost of a device.
"""

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import Callable, Coroutine, Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

from xtouch_daemon.audio.backend import AudioBackend, AudioCommandError
from xtouch_daemon.audio.loudness import plugin_installed
from xtouch_daemon.audio.model import DISCONNECTED, AudioState, Boost, Direction, device_matches
from xtouch_daemon.config.boost import BoostConfig
from xtouch_daemon.system.commands import end
from xtouch_daemon.system.tasks import Tasks, spawn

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
RESTART_DELAY = 2.0
"""Seconds before a boost that ended starts again."""
LEAVE_TIMEOUT = 2.0
"""Seconds a boost waits at its end for its streams to leave it."""
LEAVE_SETTLE = 0.5
"""Seconds a boost waits after its streams left it, before it ends: PipeWire links them anew meanwhile."""
SET_TIMEOUT = 5.0
"""Seconds `pw-cli` may take to set the gain of a boost."""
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
    marks = {PROPERTY: device}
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


class Boosts:
    """
    The boosts the configuration wants (`want()`, by device), each a `pipewire` in `directory` (where its configuration
    is written). `update()` tells it the state of the sound server: it holds each boosted device at 100 %, makes the
    boost the default instead of the device itself, and moves what plays to (records) the device itself to the boost.
    `close()` ends them all, their streams moved back first.
    """

    def __init__(
        self,
        directory: Path,
        backend: AudioBackend,
        pipewire: str = "pipewire",
        pw_cli: str = "pw-cli",
        installed: Callable[[], bool] = compressor_installed,
    ) -> None:
        self.directory = directory
        self.backend = backend
        self.pipewire = pipewire
        self.pw_cli = pw_cli
        self._installed = installed
        self.state: AudioState = DISCONNECTED
        """The state of the sound server, as `update()` told it last."""
        self._wanted: dict[Key, Wanted] = {}
        self._running: dict[Key, asyncio.Task[None]] = {}
        self._processes: dict[Key, asyncio.subprocess.Process] = {}
        self._restarting: set[Key] = set()
        self._seen: set[Key] = set()
        """The boosts the sound server had since they started: their handover is done."""
        self._busy: set[Key] = set()
        """The boosts something is done to now: settling, or their end."""
        self._held: set[Key] = set()
        """The devices that were set back to 100 % once (logged once)."""
        self._tasks = Tasks()
        self._warned = False
        self._lost = False
        self._closing = False
        """Whether `close()` began: nothing starts any more (a command of Home Assistant, a new state)."""

    def want(self, boosts: Mapping[Key, Wanted]) -> None:
        """
        Runs a boost for each of the devices and ends the others. A running boost whose decibels changed takes them at
        once, by `pw-cli`: nothing drops out. Without the plugin, none: a warning says so once.
        """
        if self._closing:
            return
        if boosts and not self._installed():
            if not self._warned:
                _LOGGER.warning(
                    f"boost of {', '.join(device for _, device in boosts)}: the Compressor of LSP Plugins is not "
                    "installed (lsp-plugins-lv2): they play without it"
                )
                self._warned = True
            boosts = {}
        for key in [key for key in self._running if key not in boosts]:
            self._start(self._end(key), f"end the boost of {key[1]}")
        for key, wanted in boosts.items():
            before = self._wanted.get(key)
            self._wanted[key] = wanted
            if key not in self._running:
                _LOGGER.info(f"boost of {key[1]}: {decibels_text(wanted.decibels)}")
                self._running[key] = spawn(self._run(key), f"boost of {key[1]}")
            elif before is not None and before.decibels != wanted.decibels:
                _LOGGER.info(f"boost of {key[1]}: {decibels_text(wanted.decibels)}")
                # for its next start, e.g. after PipeWire restarted
                self._write(key)
                self._start(self._set_gain(key), f"set the boost of {key[1]}")

    def runs(self, direction: Direction, device: str) -> bool:
        return (direction, device) in self._running

    def decibels(self, direction: Direction, device: str) -> float | None:
        """The decibels of the boost of the device that runs, None without one."""
        key = (direction, device)
        return self._wanted[key].decibels if key in self._running else None

    def update(self, state: AudioState) -> None:
        if self.state.connected and not state.connected:
            self._lost = True
        elif state.connected and self._lost:
            # a new PipeWire: the boosts still run, but their nodes were the old one's
            self._lost = False
            for key, process in self._processes.items():
                _LOGGER.info(f"boost of {key[1]}: the sound server is back, the boost starts again")
                self._restarting.add(key)
                with contextlib.suppress(ProcessLookupError):
                    process.terminate()
        self.state = state
        for boost in state.boosts:
            key = (boost.direction, boost.device)
            if key in self._running and key not in self._busy and self._due(key, boost):
                self._busy.add(key)
                self._start(self._settle(key, boost), f"settle the boost of {boost.device}")

    def _due(self, key: Key, boost: Boost) -> bool:
        """Whether the boosted device needs something: a handover, its volume, the default, its streams."""
        return key not in self._seen or boost.volume != FULL or boost.muted or boost.default or bool(boost.streams)

    async def _settle(self, key: Key, boost: Boost) -> None:
        """
        The first time: the volume of the device itself to the boost (`volume_factor()`), else the device back to
        100 % and unmuted. Then the boost is the default instead of the device, and gets its streams.
        """
        direction, device = key
        try:
            first = key not in self._seen
            self._seen.add(key)
            if first and (boost.volume != FULL or boost.muted):
                volume = round(boost.volume / volume_factor(self._wanted[key].decibels))
                _LOGGER.info(f"boost of {device}: its volume {boost.volume}% is {volume}% with the boost")
                await self.backend.set_device_volume(direction, device, volume)
                if boost.muted:
                    await self.backend.set_device_mute(direction, device, True)
            elif not first and (boost.volume != FULL or boost.muted) and key not in self._held:
                self._held.add(key)
                _LOGGER.info(f"boost of {device}: the device itself stays at {FULL}%, its boost has the volume")
            if boost.volume != FULL:
                await self.backend.set_device_volume(direction, device, FULL, raw=True)
            if boost.muted:
                await self.backend.set_device_mute(direction, device, False, raw=True)
            if boost.default:
                await self.backend.set_default(direction, device)
            for index in boost.streams:
                # pinned to the device, it stays pinned, to its boost
                await self._move(direction, index, device, raw=False)
        except AudioCommandError as e:
            _LOGGER.warning(f"boost of {device}: {e}")
        finally:
            self._busy.discard(key)

    async def _move(self, direction: Direction, index: int, device: str, raw: bool) -> None:
        if direction == Direction.OUTPUT:
            await self.backend.move_stream(index, device, raw=raw)
        else:
            await self.backend.move_capture(index, device, raw=raw)

    async def close(self) -> None:
        """Ends every boost, each after its streams went back to the device."""
        self._closing = True
        await asyncio.gather(*(self._end(key) for key in list(self._running)), return_exceptions=True)
        await self._tasks.wait_closed()

    def _start(self, coroutine: Coroutine[Any, Any, None], name: str) -> None:
        if self._closing:
            # it would run past `close()`, unwaited
            coroutine.close()
            return
        self._tasks.spawn(coroutine, name)

    def _path(self, key: Key) -> Path:
        return self.directory / f"{node_name(key[1])}.conf"

    def _write(self, key: Key) -> Path:
        """Writes the configuration of the boost's `pipewire`, with the decibels wanted now."""
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(filter_config(*key, self._wanted[key]))
        return path

    async def _set_gain(self, key: Key) -> None:
        """Sets the gain of the running boost, by `pw-cli`."""
        wanted = self._wanted[key]
        factor = 10 ** (wanted.decibels / 20)
        pairs = " ".join(f'"{each}:Mult" {factor}' for each in GAINS[len(wanted.positions)])
        try:
            process = await asyncio.create_subprocess_exec(
                self.pw_cli,
                "set-param",
                node_name(key[1]),
                "Props",
                f"{{ params = [ {pairs} ] }}",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as e:
            _LOGGER.warning(f"boost of {key[1]}: can't start {self.pw_cli}: {e.strerror or e}")
            return
        try:
            code = await asyncio.wait_for(process.wait(), SET_TIMEOUT)
        except TimeoutError:
            code = None
        finally:
            await end(process)
        if code != 0:
            _LOGGER.warning(f"boost of {key[1]}: {self.pw_cli} could not set the gain ({code})")

    async def _run(self, key: Key) -> None:
        while True:
            path = self._write(key)
            try:
                process = await asyncio.create_subprocess_exec(
                    self.pipewire,
                    "-c",
                    str(path),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
            except OSError as e:
                _LOGGER.warning(f"boost of {key[1]}: can't start {self.pipewire}: {e.strerror or e}")
                return
            self._processes[key] = process
            try:
                code = await process.wait()
            finally:
                self._processes.pop(key, None)
                await end(process)
            if key in self._restarting:
                self._restarting.discard(key)
                continue
            _LOGGER.warning(f"boost of {key[1]}: the filter ended ({code}), it starts again in {RESTART_DELAY:g} s")
            await asyncio.sleep(RESTART_DELAY)

    async def _end(self, key: Key) -> None:
        task = self._running.pop(key, None)
        if task is None:
            return
        # no more settling: the device itself gets the volume now
        self._busy.add(key)
        try:
            if await self._release(key):
                await self._left(key)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            self._busy.discard(key)
            self._seen.discard(key)
            self._held.discard(key)
            with contextlib.suppress(OSError):
                self._path(key).unlink()

    async def _release(self, key: Key) -> bool:
        """
        The volume and Mute of the boost to the device itself (`volume_factor()`), the default too, and the streams of
        the boost back to the device: nothing jumps, nothing pauses. Whether it moved any.
        """
        direction, name = key
        state = self.state
        boost = state.boost_of(direction, name)
        device = state.device(direction, name)
        if boost is None or device is None:
            return False
        try:
            fraction = device.fraction if device.fraction is not None else device.volume / 100
            volume = round(fraction * 100 * volume_factor(self._wanted[key].decibels))
            _LOGGER.info(f"boost of {name}: ends, its volume {device.volume}% is {volume}% without it")
            await self.backend.set_device_volume(direction, name, volume, raw=True)
            if device.muted != boost.muted:
                await self.backend.set_device_mute(direction, name, device.muted, raw=True)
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
        return moved

    async def _left(self, key: Key) -> None:
        """
        Waits until the sound server tells that nothing plays to (records) the boost any more, and then a moment for
        PipeWire to link them anew (at most `LEAVE_TIMEOUT`).
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + LEAVE_TIMEOUT
        while (boost := self.state.boost_of(*key)) is not None and boost.boosted:
            if loop.time() >= deadline:
                return
            await asyncio.sleep(0.05)
        await asyncio.sleep(LEAVE_SETTLE)
