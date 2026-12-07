"""
The loudness normalization of channels (`loudness` of an `apps` channel): a filter of its own per channel, the
Autogain Stereo of LSP Plugins (`lsp-plugins-lv2`) in a filter-chain of PipeWire. It measures how loud what plays is
and turns it up or down to the same loudness.

A filter is a sink (`sink_name()`) the streams of the channel play to, and a stream that plays what comes out of it to
the default output. `PROPERTY` marks both: the snapshot of the sound server keeps them apart (`AudioState.filters`),
so no channel and no pool shows them. The strip of the channel moves its streams to the sink, at 100 %, and its fader
sets the volume of the filter's stream, after the filter (`strips.apps`).

Each filter runs as a `pipewire -c <file>` of its own, for as long as the daemon wants it; it starts again when it
ended. A switch (the action `loudness`) turns the plugin off and on (`ag:enabled`), so no stream moves: a sink that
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
TUNING: dict[str, float] = {
    # what is quiet comes up at most 12 dB, and near silence (a pause, the noise of a room) not at all
    "max_on": 1,
    "max_amp": 12.0,
    "silence": -50.0,
    # the gain moves slowly with how loud it plays: up by 1 dB (`vgrow_l` 2) a second, down by 3 dB (`vfall_l` 3)
    "vgrow_l": 2,
    "tgrow_l": 1000.0,
    "vfall_l": 3,
    "tfall_l": 1000.0,
    # a sudden loud sound, 6 dB over the level, turns it down at once (12 dB in 10 ms, the plugin's), 20 ms before it
    # plays (the filter delays the sound by that), so no loud moment comes through; afterwards it comes back slowly
    "drift": 6.0,
    "lkahead": 20.0,
    "vgrow_s": 3,
    "tgrow_s": 300.0,
}
"""
The controls of the plugin other than its defaults (see `autogain_stereo.ttl`): its defaults lift quiet parts by up
to 36 dB and follow the loudness within half a second, which you hear. `vgrow_*` and `vfall_*` are steps of a list
(2: 1 dB, 3: 3 dB, 7: 12 dB), the times milliseconds, the levels LUFS.
"""


def sink_name(channel: str) -> str:
    """The node name of the sink of the filter of a channel."""
    return f"xtouch_loudness_{channel}"


def plugin_installed(dirs: tuple[str, ...] | None = None) -> bool:
    """Whether the Autogain of LSP Plugins is there: in `LV2_PATH`, else in the usual directories."""
    if dirs is None:
        dirs = tuple(os.environ["LV2_PATH"].split(":")) if os.environ.get("LV2_PATH") else LV2_DIRS
    return any((Path(directory).expanduser() / PLUGIN_FILE).is_file() for directory in dirs if directory)


def filter_config(channel: str, description: str, enabled: bool) -> str:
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
                            "control": {**TUNING, "enabled": 1 if enabled else 0},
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


class LoudnessFilters:
    """
    The filters the channels with `loudness` want (`want()`), each a `pipewire` in `directory` (where its configuration
    is written). `update()` tells it the state of the sound server, `toggle()` switches a filter off and on, `close()`
    ends them all, the streams moved back first.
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
        self._tasks: set[asyncio.Task[None]] = set()
        self._warned = False

    def want(self, channels: Mapping[str, tuple[str, bool]]) -> None:
        """
        Runs a filter for each of the channels (by id, with the name its sink shows and whether it starts on) and ends
        the others. Without the plugin, none: a warning says so once.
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
        for channel, (description, on) in channels.items():
            if channel not in self._running:
                self._enabled[channel] = on
                self._running[channel] = asyncio.create_task(
                    self._run(channel, description), name=f"loudness filter of {channel}"
                )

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
            self._start(self._switch(channel, on), f"switch the loudness filter of {channel}")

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
            path.write_text(filter_config(channel, description, self.is_on(channel)))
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

    async def _switch(self, channel: str, on: bool) -> None:
        params = f'{{ params = [ "{ENABLED}" {1.0 if on else 0.0} ] }}'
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
            _LOGGER.warning(f"loudness of {channel}: {self.pw_cli} could not switch the filter ({code})")
