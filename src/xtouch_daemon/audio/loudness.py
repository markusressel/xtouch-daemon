"""
The loudness normalization of channels (`loudness` of an `apps` channel): a filter of its own per channel, the
Autogain Stereo of LSP Plugins (`lsp-plugins-lv2`) in a filter-chain of PipeWire. It measures how loud what plays is
and turns it up or down to the same loudness.

A filter is a sink (`sink_name()`) the streams of the channel play to, and a stream that plays what comes out of it to
the default output. `PROPERTY` marks both: the snapshot of the sound server keeps them apart (`AudioState.filters`),
so no channel and no pool shows them. The strip of the channel moves its streams to the sink, at 100 %, and its fader
sets the volume of the filter's stream, after the filter (`strips.apps`).

Each filter runs as a `pipewire -c <file>` of its own, for as long as the daemon wants it; it starts again when it
ended. A switch (the action `loudness`) turns the plugin off and on (`ag:enabled`), a profile (`PROFILES`, the action
`loudness_profile`) sets its controls, so no stream moves: a sink that
goes away under a stream pauses a browser, a stream that moves does not. That is also why `close()` first moves the
streams back to the output the filter played to, with the volume and Mute of the filter, and only then ends it.
"""

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Literal, NamedTuple

from xtouch_daemon.audio.backend import AudioBackend, AudioCommandError
from xtouch_daemon.audio.model import DISCONNECTED, AudioState
from xtouch_daemon.system.commands import end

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
Profile = Literal["music", "movies", "speech"]
"""How a filter evens out the loudness, for what the channel plays."""
PROFILES: dict[Profile, dict[str, float]] = {
    # the loudness of one track like that of the next, what is loud and quiet within a track as it is: little lift,
    # a loose cap, slow
    "music": {
        "level": -10.0,
        "max_amp": 4.0,
        "silence": -45.0,
        "drift": 6.0,
        "vgrow_l": 1,
        "tgrow_l": 1000.0,
        "vfall_l": 2,
        "tfall_l": 1000.0,
    },
    # night mode: quiet dialog up, explosions down to just over the level; slow, so the gain doesn't follow each word
    "movies": {
        "level": -10.0,
        "max_amp": 9.0,
        "silence": -50.0,
        "drift": 5.0,
        "vgrow_l": 1,
        "tgrow_l": 1000.0,
        "vfall_l": 2,
        "tfall_l": 500.0,
    },
    # people in a voice chat: a quiet one comes up more and quicker, pauses keep their noise down
    "speech": {
        "level": -13.0,
        "max_amp": 15.0,
        "silence": -45.0,
        "drift": 6.0,
        "vgrow_l": 4,
        "tgrow_l": 1000.0,
        "vfall_l": 7,
        "tfall_l": 1000.0,
        "vfall_s": 4,
        "tfall_s": 20.0,
        "speriod": 30.0,
    },
}
"""
The controls of the plugin for each profile, on top of `COMMON` (see `autogain_stereo.ttl` and `AutoGain.cpp` of
lsp-dsp-units). The gain moves by `vgrow_*`/`vfall_*` (a step of a list: 1: 0.5 dB, 2: 1 dB, 3: 3 dB, 4: 6 dB, 7: 12
dB) per `tgrow_*`/`tfall_*` milliseconds: up slowly, down quicker (`_l`); a short loudness `drift` dB over `level`
(LUFS) turns it down at once (`vfall_s` per `tfall_s`). Below `silence` (LUFS) the gain stays as it is.

`level` is not the loudness that comes out: the cap over the short loudness (`speriod`, 20 ms) holds it lower. Each
`level` is measured so that a video of YouTube (about -14 LUFS) comes out as loud as it goes in (within 0.5 dB, with
`ffmpeg`'s `ebur128`): switching the filter on or off leaves the volume as it is.
"""
COMMON: dict[str, float] = {
    "max_on": 1,
    "vfall_s": 7,
    "tfall_s": 10.0,
}
"""
The controls of every profile: the lift is capped (`max_amp`), and the plugin's quick turn down. Its lookahead
(`lkahead`) stays 0: its code delays the sound and then drops the delayed sound, so it would do nothing.
"""


def controls(profile: Profile) -> dict[str, float]:
    """All the controls of the plugin for a profile, but `enabled`."""
    return {**COMMON, **PROFILES[profile]}


def sink_name(channel: str) -> str:
    """The node name of the sink of the filter of a channel."""
    return f"xtouch_loudness_{channel}"


def plugin_installed(dirs: tuple[str, ...] | None = None) -> bool:
    """Whether the Autogain of LSP Plugins is there: in `LV2_PATH`, else in the usual directories."""
    if dirs is None:
        dirs = tuple(os.environ["LV2_PATH"].split(":")) if os.environ.get("LV2_PATH") else LV2_DIRS
    return any((Path(directory).expanduser() / PLUGIN_FILE).is_file() for directory in dirs if directory)


def filter_config(channel: str, description: str, enabled: bool, profile: Profile) -> str:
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
                            "control": {**controls(profile), "enabled": 1 if enabled else 0},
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
    ) -> None:
        self.directory = directory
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
        self._tasks: set[asyncio.Task[None]] = set()
        self._warned = False

    def want(self, channels: Mapping[str, Wanted]) -> None:
        """
        Runs a filter for each of the channels (by id) and ends the others. A filter that runs already takes a profile
        the configuration changed. Without the plugin, none: a warning says so once.
        """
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
                self._enabled[channel] = wanted.on
                self._profiles[channel] = wanted.profile
                self._running[channel] = asyncio.create_task(
                    self._run(channel, wanted.description), name=f"loudness filter of {channel}"
                )
            elif self._configured.get(channel) != wanted.profile:
                self.set_profile(channel, wanted.profile)
            self._configured[channel] = wanted.profile

    def update(self, state: AudioState) -> None:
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
        if channel in self._running:
            self._start(self._set(channel, {ENABLED: 1.0 if on else 0.0}), f"switch the loudness filter of {channel}")

    def profile(self, channel: str) -> Profile:
        """The profile the filter of the channel plays with."""
        return self._profiles.get(channel, "music")

    def next_profile(self, channel: str) -> Profile:
        """Gives the filter of the channel the next profile (after `speech` the first), and tells it."""
        names: tuple[Profile, ...] = tuple(PROFILES)
        profile = names[(names.index(self.profile(channel)) + 1) % len(names)]
        self.set_profile(channel, profile)
        return profile

    def set_profile(self, channel: str, profile: Profile) -> None:
        self._profiles[channel] = profile
        _LOGGER.info(f"loudness of {channel}: {profile}")
        if channel in self._running:
            self._start(self._set(channel, controls(profile)), f"set the loudness profile of {channel}")

    async def close(self) -> None:
        """Ends every filter, each after its streams went back to the output it played to."""
        await asyncio.gather(*(self._end(channel) for channel in list(self._running)), return_exceptions=True)
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _start(self, coroutine: object, name: str) -> None:
        task = asyncio.create_task(coroutine, name=name)  # type: ignore[arg-type]
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, channel: str, description: str) -> None:
        path = self.directory / f"loudness-{channel}.conf"
        while True:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(filter_config(channel, description, self.is_on(channel), self.profile(channel)))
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
            try:
                code = await process.wait()
            finally:
                await end(process)
            _LOGGER.warning(f"loudness of {channel}: the filter ended ({code}), it starts again in {RESTART_DELAY:g} s")
            await asyncio.sleep(RESTART_DELAY)

    async def _end(self, channel: str) -> None:
        task = self._running.get(channel)
        if task is None:
            return
        if await self._release(channel):
            await self._left(channel)
        if self._running.get(channel) is task:
            del self._running[channel]
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        with contextlib.suppress(OSError):
            (self.directory / f"loudness-{channel}.conf").unlink()

    async def _release(self, channel: str) -> bool:
        """
        Moves the streams of the filter to the output it plays to, with its volume and Mute: nothing pauses. Whether
        it moved any.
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
                if output.muted != stream.muted:
                    await self.backend.set_stream_mute(stream.index, output.muted)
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
