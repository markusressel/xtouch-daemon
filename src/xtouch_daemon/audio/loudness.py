"""
The loudness normalization of channels (`loudness` of an `apps` channel): a filter of its own per channel, the
Autogain Stereo of LSP Plugins (`lsp-plugins-lv2`) in a filter-chain of PipeWire. It measures how loud what plays is
and turns it up or down to the same loudness.

A filter is a sink (`sink_name()`) the streams of the channel play to, and a stream that plays what comes out of it to
the default output. `PROPERTY` marks both: the snapshot of the sound server keeps them apart (`AudioState.filters`),
so no channel and no pool shows them. The strip of the channel moves its streams to the sink, at 100 %, and its fader
sets the volume of the filter's stream, after the filter (`strips.apps`).

Each filter runs as a `pipewire -c <file>` of its own, for as long as the daemon wants it; it starts again when it
ended, and at once when the sound server comes back after it was lost: a filter keeps running when PipeWire restarts,
but its sink went with the old PipeWire. A switch (the action `loudness`) turns the plugin off and on
(`ag:enabled`), a profile (`[loudness]`, the action `loudness_profile`) sets its controls, so no stream moves: a sink
that goes away under a stream pauses a browser, a stream that moves does not. That is also why `close()` first moves the
streams back to the output the filter played to, with the volume and Mute of the filter, and only then ends it.
"""

import asyncio
import contextlib
import json
import logging
import math
import os
from collections.abc import Callable, Coroutine, Mapping
from pathlib import Path
from typing import Any, NamedTuple, get_args

from xtouch_daemon.audio.backend import AudioBackend, AudioCommandError
from xtouch_daemon.audio.model import DISCONNECTED, AudioState
from xtouch_daemon.config.loudness import LoudnessConfig, LoudnessProfileConfig, Profile
from xtouch_daemon.system.commands import end
from xtouch_daemon.system.tasks import Tasks, spawn

_LOGGER = logging.getLogger(__name__)

PROPERTY = "xtouch.loudness"
"""The property of the sink and the stream of a filter: the channel it is of."""
PLUGIN = "http://lsp-plug.in/plugins/lv2/autogain_stereo"
PLUGIN_FILE = Path("lsp-plugins.lv2") / "autogain_stereo.ttl"
"""Where the plugin is, in a directory of LV2 plugins."""
LV2_DIRS = ("~/.lv2", "/usr/local/lib/lv2", "/usr/lib/lv2")
"""Where LV2 plugins are without `LV2_PATH`."""
ENABLED = "ag:enabled"
"""The control of the plugin that turns it on (1) and off (0)."""
RESTART_DELAY = 2.0
"""Seconds before a filter that ended starts again."""
LEAVE_TIMEOUT = 2.0
"""Seconds a filter waits at its end for its streams to leave it."""
LEAVE_SETTLE = 0.5
"""Seconds a filter waits after its streams left it, before it ends: PipeWire links them anew meanwhile."""
SWITCH_TIMEOUT = 5.0
"""Seconds `pw-cli` may take to switch a filter."""
AMOUNTS = (0.1, 0.5, 1.0, 3.0, 6.0, 9.0, 10.0, 12.0, 15.0, 18.0, 20.0, 21.0, 24.0)
"""The decibels the plugin's `vgrow_*` and `vfall_*` choose from, by index."""
TIMES = (10.0, 10000.0)
"""The milliseconds its `tgrow_l` and `tfall_l` take, at least and at most."""
FIXED: dict[str, float] = {"max_on": 1, "vfall_s": 7, "tfall_s": 10.0, "lkahead": 0.0}
"""
The controls of every profile: the lift is capped (`max_amp`), a sudden loud part goes down by 12 dB in 10 ms. The
lookahead stays 0: the plugin's code delays the sound and then drops the delayed sound, so it does nothing.
"""
EXTRA: dict[Profile, dict[str, float]] = {"speech": {"vfall_s": 4, "tfall_s": 20.0, "speriod": 30.0}}
"""
The controls a profile has on top: a shout in a voice chat goes down more softly (6 dB in 20 ms), measured over a
syllable (30 ms).
"""


def speed(decibels_per_second: float) -> tuple[int, float]:
    """A speed as the plugin takes it: the index of an amount (`AMOUNTS`) and the milliseconds it takes."""

    def off(index: int) -> float:
        milliseconds = AMOUNTS[index] / decibels_per_second * 1000
        inside = TIMES[0] <= milliseconds <= TIMES[1]
        # in its range, and near a second: the plugin steps the gain by the amount over the time
        return (0.0 if inside else 1e9) + abs(math.log(milliseconds / 1000))

    index = min(range(len(AMOUNTS)), key=off)
    milliseconds = AMOUNTS[index] / decibels_per_second * 1000
    return index, min(max(milliseconds, TIMES[0]), TIMES[1])


def controls(profile: Profile, settings: LoudnessProfileConfig) -> dict[str, float]:
    """All the controls of the plugin for a profile with its settings (`[loudness]`), but `enabled`."""
    grow, grow_time = speed(settings.rise)
    fall, fall_time = speed(settings.fall)
    return {
        **FIXED,
        "level": settings.level,
        "max_amp": settings.max_lift,
        "drift": settings.peak_cap,
        "silence": settings.silence,
        "vgrow_l": grow,
        "tgrow_l": grow_time,
        "vfall_l": fall,
        "tfall_l": fall_time,
        **EXTRA.get(profile, {}),
    }


LEVELING_HEADROOM = 10.0
"""
Decibels the leveler of each participant aims below the `level` of `[loudness.speech]`. Mumble clips its mix at full
scale, and the peaks of speech are 12 to 20 dB above its loudness: at -13 LUFS they would be cut. The filter of the
channel of the voice chat (`loudness_profile = "speech"`) brings the mix to the level after it, where nothing clips.
"""


def leveling(settings: LoudnessProfileConfig) -> dict[str, float]:
    """
    The controls of the leveler of each participant in a voice chat (`[voip] leveling`): the profile `speech`,
    `LEVELING_HEADROOM` below its level.
    """
    return {
        **controls("speech", settings),
        "level": settings.level - LEVELING_HEADROOM,
        ENABLED.removeprefix("ag:"): 1.0,
    }


def sink_name(channel: str) -> str:
    """The node name of the sink of the filter of a channel."""
    return f"xtouch_loudness_{channel}"


def plugin_installed(dirs: tuple[str, ...] | None = None, file: Path = PLUGIN_FILE) -> bool:
    """
    Whether a plugin of LSP Plugins is there (`file`, by default the Autogain): in `LV2_PATH`, else in the usual
    directories.
    """
    if dirs is None:
        dirs = tuple(os.environ["LV2_PATH"].split(":")) if os.environ.get("LV2_PATH") else LV2_DIRS
    return any((Path(directory).expanduser() / file).is_file() for directory in dirs if directory)


def filter_config(channel: str, description: str, enabled: bool, values: Mapping[str, float]) -> str:
    """The configuration of the `pipewire` that runs the filter of a channel (SPA-JSON, of which JSON is a part)."""
    name = sink_name(channel)
    modules = [
        {"name": "libpipewire-module-rt", "args": {}, "flags": ["ifexists", "nofail"]},
        {"name": "libpipewire-module-protocol-native"},
        {"name": "libpipewire-module-client-node"},
        {"name": "libpipewire-module-adapter"},
        {
            "name": "libpipewire-module-filter-chain",
            "args": {
                "node.description": description,
                "media.name": description,
                "filter.graph": {
                    "nodes": [
                        {
                            "type": "lv2",
                            "name": "ag",
                            "plugin": PLUGIN,
                            "control": {**values, "enabled": 1 if enabled else 0},
                        }
                    ],
                    "inputs": ["ag:in_l", "ag:in_r"],
                    "outputs": ["ag:out_l", "ag:out_r"],
                },
                "capture.props": {
                    "node.name": name,
                    "media.class": "Audio/Sink",
                    "audio.position": ["FL", "FR"],
                    PROPERTY: channel,
                },
                "playback.props": {
                    "node.name": f"{name}_out",
                    "node.passive": True,
                    "audio.position": ["FL", "FR"],
                    PROPERTY: channel,
                },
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


class Wanted(NamedTuple):
    """A filter a channel wants: the name its sink shows, whether it starts on, and its profile."""

    description: str
    on: bool
    profile: Profile


LOUDNESS_FILE_NAME = "loudness.json"
"""The file of the loudness switched by hand, in the state directory of the daemon."""


class Remembered(NamedTuple):
    """A filter switched by hand: on or off, its profile, and the configuration (on, profile) it was switched from."""

    on: bool
    profile: Profile
    configured: tuple[bool, Profile]


def _read_memory(path: Path) -> dict[str, Remembered]:
    """What `LoudnessFilters._remember()` kept; nothing without a readable file (errors are logged)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        _LOGGER.warning(f"Can't read the loudness switched by hand from {path}: {e}")
        return {}
    profiles: tuple[Profile, ...] = get_args(Profile)
    result: dict[str, Remembered] = {}
    try:
        for channel, kept in data.items():
            on, profile, (configured_on, configured_profile) = kept["on"], kept["profile"], kept["configured"]
            if profile in profiles and configured_profile in profiles:
                result[str(channel)] = Remembered(bool(on), profile, (bool(configured_on), configured_profile))
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        _LOGGER.warning(f"Can't read the loudness switched by hand from {path}: {e}")
        return {}
    return result


class LoudnessFilters:
    """
    The filters the channels with `loudness` want (`want()`), each a `pipewire` in `directory` (where its configuration
    is written). `update()` tells it the state of the sound server, `toggle()` switches a filter off and on,
    `next_profile()` gives it the next profile, `close()` ends them all, the streams moved back first.
    """

    def __init__(
        self,
        directory: Path,
        backend: AudioBackend,
        pipewire: str = "pipewire",
        pw_cli: str = "pw-cli",
        installed: Callable[[], bool] = plugin_installed,
        memory: Path | None = None,
    ) -> None:
        """`memory` keeps what was switched by hand across restarts (None: nowhere), see `_remember()`."""
        self.directory = directory
        self.memory = memory
        self._remembered: dict[str, Remembered] = _read_memory(memory) if memory is not None else {}
        """What was switched by hand, by channel, and the configuration it was switched from."""
        self.backend = backend
        self.pipewire = pipewire
        self.pw_cli = pw_cli
        self._installed = installed
        self.state: AudioState = DISCONNECTED
        """The state of the sound server, as `update()` told it last."""
        self._running: dict[str, asyncio.Task[None]] = {}
        self._enabled: dict[str, bool] = {}
        self._profiles: dict[str, Profile] = {}
        """The profile each filter plays with now."""
        self._configured: dict[str, Profile] = {}
        """The profile of each channel in the configuration."""
        self._configured_on: dict[str, bool] = {}
        """Whether each channel starts on in the configuration."""
        self.settings = LoudnessConfig()
        """The settings of the profiles (`[loudness]`)."""
        self._applied: dict[str, dict[str, float]] = {}
        """The controls each running filter got last."""
        self._tasks = Tasks()
        self._warned = False
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        """The `pipewire` of each filter that runs now."""
        self._restarting: set[str] = set()
        """The filters ended to start again at once, with the sound server that came back."""
        self._lost = False
        """Whether the sound server was lost since the daemon was connected to it."""
        self._closing = False
        """Whether `close()` began: nothing starts any more (a command of Home Assistant, a new state)."""

    def want(self, channels: Mapping[str, Wanted], settings: LoudnessConfig | None = None) -> None:
        """
        Runs a filter for each of the channels (by id) and ends the others. A filter that runs already takes a profile
        the configuration changed, and changed `settings` of its profile. Without the plugin, none: a warning says so
        once.
        """
        if self._closing:
            return
        if settings is not None:
            self.settings = settings
        if channels and not self._installed():
            if not self._warned:
                _LOGGER.warning(
                    f"loudness of {', '.join(channels)}: the Autogain of LSP Plugins is not installed "
                    "(lsp-plugins-lv2): the channels play without it"
                )
                self._warned = True
            channels = {}
        for channel in [channel for channel in self._running if channel not in channels]:
            self._start(self._end(channel), f"end the loudness filter of {channel}")
        for channel, wanted in channels.items():
            if channel not in self._running:
                kept = self._remembered.get(channel)
                # what was switched by hand, unless the configuration changed since
                use = kept if kept is not None and kept.configured == (wanted.on, wanted.profile) else None
                self._configured[channel], self._configured_on[channel] = wanted.profile, wanted.on
                self._enabled[channel] = use.on if use is not None else wanted.on
                self._profiles[channel] = use.profile if use is not None else wanted.profile
                self._running[channel] = spawn(self._run(channel, wanted.description), f"loudness filter of {channel}")
                continue
            changed_on = self._configured_on.get(channel) != wanted.on
            changed_profile = self._configured.get(channel) != wanted.profile
            self._configured[channel], self._configured_on[channel] = wanted.profile, wanted.on
            if changed_on and self.is_on(channel) != wanted.on:
                self.toggle(channel)
            if changed_profile:
                self.set_profile(channel, wanted.profile)
            else:
                self._apply(channel)

    def update(self, state: AudioState) -> None:
        if self.state.connected and not state.connected:
            self._lost = True
        elif state.connected and self._lost:
            # a new PipeWire: the filters still run, but their sinks were the old one's
            self._lost = False
            for channel, process in self._processes.items():
                _LOGGER.info(f"loudness of {channel}: the sound server is back, the filter starts again")
                self._restarting.add(channel)
                with contextlib.suppress(ProcessLookupError):
                    process.terminate()
        self.state = state

    def runs(self, channel: str) -> bool:
        """Whether the daemon runs a filter for the channel (its stream may not be there yet)."""
        return channel in self._running

    def is_on(self, channel: str) -> bool:
        """Whether the filter of the channel normalizes; off, the sound goes through it as it is."""
        return self._enabled.get(channel, True)

    def toggle(self, channel: str) -> None:
        """Switches the filter of the channel off, or on again."""
        on = not self.is_on(channel)
        self._enabled[channel] = on
        _LOGGER.info(f"loudness of {channel}: {'on' if on else 'off'}")
        self._remember(channel)
        if channel in self._running:
            self._start(self._set(channel, {ENABLED: 1.0 if on else 0.0}), f"switch the loudness filter of {channel}")

    def profile(self, channel: str) -> Profile:
        """The profile the filter of the channel plays with."""
        return self._profiles.get(channel, "music")

    def next_profile(self, channel: str) -> Profile:
        """Gives the filter of the channel the next profile (after `speech` the first), and tells it."""
        names: tuple[Profile, ...] = get_args(Profile)
        profile = names[(names.index(self.profile(channel)) + 1) % len(names)]
        self.set_profile(channel, profile)
        return profile

    def set_profile(self, channel: str, profile: Profile) -> None:
        self._profiles[channel] = profile
        _LOGGER.info(f"loudness of {channel}: {profile}")
        self._remember(channel)
        self._apply(channel)

    def _remember(self, channel: str) -> None:
        """
        Keeps the switch and the profile of the channel for the next start, with the configuration they were switched
        from: a change of the configuration wins over them. Errors are logged.
        """
        if channel not in self._configured:
            return
        self._remembered[channel] = Remembered(
            self.is_on(channel), self.profile(channel), (self._configured_on[channel], self._configured[channel])
        )
        if self.memory is None:
            return
        data = {
            name: {"on": kept.on, "profile": kept.profile, "configured": list(kept.configured)}
            for name, kept in self._remembered.items()
        }
        try:
            self.memory.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.memory.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temporary.replace(self.memory)
        except OSError as e:
            _LOGGER.warning(f"Can't keep the loudness of {channel} in {self.memory}: {e}")

    def _values(self, channel: str) -> dict[str, float]:
        """The controls of the filter of the channel, for its profile."""
        profile = self.profile(channel)
        return controls(profile, self.settings.of(profile))

    def _apply(self, channel: str) -> None:
        """Sets the controls of the running filter of the channel, if they changed."""
        values = self._values(channel)
        if channel in self._running and values != self._applied.get(channel):
            self._applied[channel] = values
            self._start(self._set(channel, values), f"set the loudness profile of {channel}")

    async def close(self) -> None:
        """Ends every filter, each after its streams went back to the output it played to."""
        self._closing = True
        await asyncio.gather(*(self._end(channel) for channel in list(self._running)), return_exceptions=True)
        await self._tasks.wait_closed()

    def _start(self, coroutine: Coroutine[Any, Any, None], name: str) -> None:
        if self._closing:
            # it would run past `close()`, unwaited
            coroutine.close()
            return
        self._tasks.spawn(coroutine, name)

    async def _run(self, channel: str, description: str) -> None:
        path = self.directory / f"loudness-{channel}.conf"
        while True:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._applied[channel] = self._values(channel)
            path.write_text(filter_config(channel, description, self.is_on(channel), self._applied[channel]))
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
                _LOGGER.warning(f"loudness of {channel}: can't start {self.pipewire}: {e.strerror or e}")
                return
            self._processes[channel] = process
            try:
                code = await process.wait()
            finally:
                self._processes.pop(channel, None)
                await end(process)
            if channel in self._restarting:
                self._restarting.discard(channel)
                continue
            _LOGGER.warning(f"loudness of {channel}: the filter ended ({code}), it starts again in {RESTART_DELAY:g} s")
            await asyncio.sleep(RESTART_DELAY)

    async def _end(self, channel: str) -> None:
        # it runs no more from now on: the strip stops moving streams into it while they move out
        task = self._running.pop(channel, None)
        if task is None:
            return
        self._applied.pop(channel, None)
        if await self._release(channel):
            await self._left(channel)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        with contextlib.suppress(OSError):
            (self.directory / f"loudness-{channel}.conf").unlink()

    async def _release(self, channel: str) -> bool:
        """
        Moves the streams of the filter to the output it plays to, with its volume, and muted if it is: nothing
        pauses. Whether it moved any.
        """
        state = self.state
        output = state.filter_of(channel)
        if output is None or output.sink is None:
            return False
        sink = sink_name(channel)
        moved = False
        for stream in [stream for stream in state.streams if stream.sink == sink]:
            try:
                await self.backend.set_stream_volume(stream.index, output.volume)
                if output.muted and not stream.muted:
                    # a Mute of the application itself stays
                    await self.backend.set_stream_mute(stream.index, True)
                await self.backend.move_stream(stream.index, output.sink)
                moved = True
            except AudioCommandError as e:
                _LOGGER.warning(f"loudness of {channel}: {stream.app} stays on the filter: {e}")
        return moved

    async def _left(self, channel: str) -> None:
        """
        Waits until the sound server tells that no stream plays to the filter any more, and then a moment for PipeWire
        to link them anew (at most `LEAVE_TIMEOUT`): a filter ended before that still pauses a browser.
        """
        sink = sink_name(channel)
        deadline = asyncio.get_running_loop().time() + LEAVE_TIMEOUT
        while any(stream.sink == sink for stream in self.state.streams):
            if asyncio.get_running_loop().time() >= deadline:
                return
            await asyncio.sleep(0.05)
        await asyncio.sleep(LEAVE_SETTLE)

    async def _set(self, channel: str, values: Mapping[str, float]) -> None:
        """Sets controls of the running filter (`enabled` or those of a profile), by `pw-cli`."""
        pairs = " ".join(
            f'"{name if name.startswith("ag:") else "ag:" + name}" {float(value)}' for name, value in values.items()
        )
        params = f"{{ params = [ {pairs} ] }}"
        try:
            process = await asyncio.create_subprocess_exec(
                self.pw_cli,
                "set-param",
                sink_name(channel),
                "Props",
                params,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as e:
            _LOGGER.warning(f"loudness of {channel}: can't start {self.pw_cli}: {e.strerror or e}")
            return
        try:
            code = await asyncio.wait_for(process.wait(), SWITCH_TIMEOUT)
        except TimeoutError:
            code = None
        finally:
            await end(process)
        if code != 0:
            _LOGGER.warning(f"loudness of {channel}: {self.pw_cli} could not set the filter ({code})")
