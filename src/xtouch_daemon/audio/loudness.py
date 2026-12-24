"""
The loudness normalization of channels (`loudness` of an `apps` channel): a filter of its own per channel, the
Autogain Stereo of LSP Plugins (`lsp-plugins-lv2`) in a filter-chain of PipeWire. It measures how loud what plays is
and turns it up or down to the same loudness. After it, the Compressor Stereo of LSP Plugins turns a short scream or
bang down at once, for the profile `night`; the other profiles have it too, with a ratio of 1 that turns nothing down,
so a switch of the profile stays a change of controls.

A filter is a sink (`sink_name()`) the streams of the channel play to, and a stream that plays what comes out of it to
the default output. `PROPERTY` marks both: the snapshot of the sound server keeps them apart (`AudioState.filters`),
so no channel and no pool shows them. The strip of the channel moves its streams to the sink, at 100 %, and its fader
sets the volume of the filter's stream, after the filter (`strips.apps`).

Each filter runs as a `pipewire -c <file>` of its own, for as long as the daemon wants it (`audio.filters`: it starts
again when it ended, after a backoff, and at once when the sound server comes back after it was lost). A switch (the
action `loudness`) turns the plugins off and on (`SWITCHES`), a profile (`[loudness]`, the action `loudness_profile`)
sets its controls, so no stream moves: a sink that goes away under a stream pauses a browser, a stream that moves does
not. That is also why `close()` first moves the streams back to the output the filter played to, with the volume and
Mute of the filter, and only then ends it.
"""

import json
import logging
import math
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NamedTuple, get_args

from xtouch_daemon.audio.backend import AudioBackend, AudioCommandError
from xtouch_daemon.audio.filters import STAY_LOADED, Filters, Launcher
from xtouch_daemon.config.loudness import LoudnessConfig, LoudnessProfileConfig, NightConfig, Profile
from xtouch_daemon.system.tasks import Supervisor

_LOGGER = logging.getLogger(__name__)

PROPERTY = "xtouch.loudness"
"""The property of the sink and the stream of a filter: the channel it is of."""
PLUGIN = "http://lsp-plug.in/plugins/lv2/autogain_stereo"
PLUGIN_FILE = Path("lsp-plugins.lv2") / "autogain_stereo.ttl"
"""Where the plugin is, in a directory of LV2 plugins."""
LV2_DIRS = ("~/.lv2", "/usr/local/lib/lv2", "/usr/lib/lv2")
"""Where LV2 plugins are without `LV2_PATH`."""
COMPRESSOR = "http://lsp-plug.in/plugins/lv2/compressor_stereo"
"""The compressor after the Autogain, in the same filter-chain."""
ENABLED = "ag:enabled"
"""The control of the Autogain that turns it on (1) and off (0)."""
SWITCHES: tuple[str, ...] = (ENABLED, "comp:enabled")
"""The controls that turn the filter on and off: the Autogain and the compressor."""
AMOUNTS = (0.1, 0.5, 1.0, 3.0, 6.0, 9.0, 10.0, 12.0, 15.0, 18.0, 20.0, 21.0, 24.0)
"""The decibels the plugin's `vgrow_*` and `vfall_*` choose from, by index."""
TIMES = (10.0, 10000.0)
"""The milliseconds its `tgrow_l` and `tfall_l` take, at least and at most."""
FIXED: dict[str, float] = {"max_on": 1, "vfall_s": 7, "tfall_s": 10.0, "speriod": 20.0, "lkahead": 0.0}
"""
The controls of every profile: the lift is capped (`max_amp`), a sudden loud part goes down by 12 dB in 10 ms,
measured over 20 ms (`speriod`, the plugin's default). The lookahead stays 0: the plugin's code delays the sound and
then drops the delayed sound, so it does nothing. Each profile sets the same controls, so a switch leaves none of the
last one behind.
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


COMPRESSING: dict[str, float] = {"cm": 0, "sct": 0, "scm": 1, "scr": 80.0, "scs": 5, "sla": 0.0, "at": 5.0, "rt": 200.0}
"""
The controls of the compressor in every profile: it turns down (`cm`) by the RMS (`scm`) over 80 ms (`scr`) of the
louder side (`scs` Max: a scream on one side counts in full, not 6 dB low as in the middle), within 5 ms (`at`), and
back up within 200 ms (`rt`). 80 ms catch a scream (0.3 to 0.8 s) and let the syllables of dialog pass more than 10 ms
(scripts/loudness_lab.py: the same screams down for less of the dialog). No lookahead (`sla`): it would delay the
sound.
"""
MAKEUP = 2.0
"""
Decibels the compressor of `night` turns everything up by after it, at a ratio of `MAKEUP_RATIO`: as much as it turns
the dialog down, measured, so a switch between `movies` and `night` keeps the dialog as loud. Other ratios scale it by
1 - 1/ratio (none at 1).
"""
MAKEUP_RATIO = 8.0
"""The ratio `MAKEUP` was measured at (the default of `compress_ratio`)."""
THRESHOLD_MIN = -60.0
"""The lowest threshold of the compressor, in dBFS (its `al` takes 0.001 at least)."""
COMPRESSOR_OFF: dict[str, float] = {"al": 1.0, "cr": 1.0, "mk": 1.0}
"""
The threshold (`al`, 0 dBFS), ratio (`cr`) and makeup gain (`mk`) of the compressor in a profile without it: a ratio
of 1 turns nothing down, so the sound goes through as it is (in the lab, the difference to a filter without the
compressor is below -110 dBFS).
"""


def autogain(profile: Profile, settings: LoudnessProfileConfig) -> dict[str, float]:
    """The controls of the Autogain for a profile with its settings (`[loudness]`), but `enabled`."""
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


def compressor(settings: LoudnessProfileConfig) -> dict[str, float]:
    """
    The controls of the compressor for a profile with its settings, but `enabled`: those of `night`
    (`compress_above`, `compress_ratio`), and `COMPRESSOR_OFF` for the others.
    """
    if not isinstance(settings, NightConfig):
        return {**COMPRESSING, **COMPRESSOR_OFF}
    threshold = min(max(settings.level + settings.compress_above, THRESHOLD_MIN), 0.0)
    # what the compressor takes off a sound over the threshold grows with 1 - 1/ratio: none at a ratio of 1
    makeup = MAKEUP * (1 - 1 / settings.compress_ratio) / (1 - 1 / MAKEUP_RATIO)
    return {**COMPRESSING, "al": 10 ** (threshold / 20), "cr": settings.compress_ratio, "mk": 10 ** (makeup / 20)}


def controls(profile: Profile, settings: LoudnessProfileConfig) -> dict[str, float]:
    """
    All the controls of the filter for a profile with its settings, but `enabled`, by their names in the graph: the
    Autogain's start with `ag:`, the compressor's with `comp:`.
    """
    return {
        **{f"ag:{name}": value for name, value in autogain(profile, settings).items()},
        **{f"comp:{name}": value for name, value in compressor(settings).items()},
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
        **autogain("speech", settings),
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
    """
    The configuration of the `pipewire` that runs the filter of a channel (SPA-JSON, of which JSON is a part), with the
    controls of `controls()`.
    """
    name = sink_name(channel)
    switch = 1 if enabled else 0

    def of(node: str) -> dict[str, float]:
        return {key.removeprefix(f"{node}:"): value for key, value in values.items() if key.startswith(f"{node}:")}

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
                        {"type": "lv2", "name": "ag", "plugin": PLUGIN, "control": {**of("ag"), "enabled": switch}},
                        {
                            "type": "lv2",
                            "name": "comp",
                            "plugin": COMPRESSOR,
                            "control": {**of("comp"), "enabled": switch},
                        },
                    ],
                    "links": [
                        {"output": "ag:out_l", "input": "comp:in_l"},
                        {"output": "ag:out_r", "input": "comp:in_r"},
                    ],
                    "inputs": ["ag:in_l", "ag:in_r"],
                    "outputs": ["comp:out_l", "comp:out_r"],
                },
                "capture.props": {
                    "node.name": name,
                    "media.class": "Audio/Sink",
                    "audio.position": ["FL", "FR"],
                    PROPERTY: channel,
                    **STAY_LOADED,
                },
                "playback.props": {
                    "node.name": f"{name}_out",
                    "node.passive": True,
                    "audio.position": ["FL", "FR"],
                    PROPERTY: channel,
                    **STAY_LOADED,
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


PROFILES: tuple[Profile, ...] = get_args(Profile)
"""Every profile, in the order `next_profile()` steps through them by default."""


class Wanted(NamedTuple):
    """
    A filter a channel wants: the name its sink shows, whether it starts on, its profile, and the profiles
    `next_profile()` steps through (`loudness_profiles`).
    """

    description: str
    on: bool
    profile: Profile
    profiles: tuple[Profile, ...] = PROFILES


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
    profiles = PROFILES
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


class LoudnessFilters(Filters[str]):
    """
    The filters the channels with `loudness` want (`want()`), each a `pipewire` in `directory` (where its configuration
    is written, see `audio.filters`). `update()` tells it the state of the sound server, `toggle()` switches a filter
    off and on, `next_profile()` gives it the next profile, `close()` ends them all, the streams moved back first.
    """

    def __init__(
        self,
        directory: Path,
        backend: AudioBackend,
        pipewire: str = "pipewire",
        pw_cli: str = "pw-cli",
        installed: Callable[[], bool] = plugin_installed,
        memory: Path | None = None,
        supervisor: Supervisor | None = None,
        launcher: Launcher | None = None,
    ) -> None:
        """`memory` keeps what was switched by hand across restarts (None: nowhere), see `_remember()`."""
        super().__init__(
            directory,
            backend,
            pipewire=pipewire,
            pw_cli=pw_cli,
            installed=installed,
            supervisor=supervisor,
            launcher=launcher,
        )
        self.memory = memory
        self._remembered: dict[str, Remembered] = _read_memory(memory) if memory is not None else {}
        """What was switched by hand, by channel, and the configuration it was switched from."""
        self._descriptions: dict[str, str] = {}
        """The name the sink of each filter shows."""
        self._enabled: dict[str, bool] = {}
        self._profiles: dict[str, Profile] = {}
        """The profile each filter plays with now."""
        self._cycles: dict[str, tuple[Profile, ...]] = {}
        """The profiles `next_profile()` steps through, by channel."""
        self._configured: dict[str, Profile] = {}
        """The profile of each channel in the configuration."""
        self._configured_on: dict[str, bool] = {}
        """Whether each channel starts on in the configuration."""
        self.settings = LoudnessConfig()
        """The settings of the profiles (`[loudness]`)."""
        self._applied: dict[str, dict[str, float]] = {}
        """The controls each running filter got last."""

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
        if not self._usable(
            channels,
            lambda: (
                f"loudness of {', '.join(channels)}: the Autogain of LSP Plugins is not installed "
                "(lsp-plugins-lv2): the channels play without it"
            ),
        ):
            channels = {}
        for channel in [channel for channel in self._running if channel not in channels]:
            self._stop(channel)
        for channel, wanted in channels.items():
            self._cycles[channel] = wanted.profiles
            if channel not in self._running:
                kept = self._remembered.get(channel)
                # what was switched by hand, unless the configuration changed since
                use = kept if kept is not None and kept.configured == (wanted.on, wanted.profile) else None
                self._configured[channel], self._configured_on[channel] = wanted.profile, wanted.on
                self._enabled[channel] = use.on if use is not None else wanted.on
                # a profile switched by hand that is no longer among the channel's: the configured one
                kept_profile = use.profile if use is not None and use.profile in wanted.profiles else None
                self._profiles[channel] = kept_profile or wanted.profile
                self._descriptions[channel] = wanted.description
                self._launch(channel)
                continue
            changed_on = self._configured_on.get(channel) != wanted.on
            changed_profile = self._configured.get(channel) != wanted.profile
            self._configured[channel], self._configured_on[channel] = wanted.profile, wanted.on
            if changed_on and self.is_on(channel) != wanted.on:
                self.toggle(channel)
            if changed_profile or self.profile(channel) not in wanted.profiles:
                self.set_profile(channel, wanted.profile)
            else:
                self._apply(channel)

    def runs(self, channel: str) -> bool:
        """Whether the daemon runs a filter for the channel (its stream may not be there yet)."""
        return self.is_running(channel)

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
            switches = dict.fromkeys(SWITCHES, 1.0 if on else 0.0)
            self._start(self._set(channel, switches), f"switch the loudness filter of {channel}")

    def profile(self, channel: str) -> Profile:
        """The profile the filter of the channel plays with."""
        return self._profiles.get(channel, "music")

    def next_profile(self, channel: str) -> Profile:
        """
        Gives the filter of the channel the next of its profiles (`Wanted.profiles`, after the last the first), and
        tells it. From a profile not among them, the first.
        """
        names = self._cycles.get(channel, PROFILES)
        now = self.profile(channel)
        profile = names[(names.index(now) + 1) % len(names)] if now in names else names[0]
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

    def _name(self, key: str) -> str:
        return f"loudness of {key}"

    def _component(self, key: str) -> str:
        return f"loudness filter of {key}"

    def _path(self, key: str) -> Path:
        return self.directory / f"loudness-{key}.conf"

    def _is_file(self, name: str) -> bool:
        return name.startswith("loudness-") and name.endswith(".conf")

    def _node_name(self, key: str) -> str:
        return sink_name(key)

    def _config(self, key: str) -> str:
        """Its configuration, with the controls of its profile now (which it got last, see `_apply()`)."""
        self._applied[key] = self._values(key)
        return filter_config(key, self._descriptions.get(key, key), self.is_on(key), self._applied[key])

    def _ending(self, key: str) -> None:
        self._applied.pop(key, None)

    async def _release(self, key: str) -> bool:
        """
        Moves the streams of the filter to the output it plays to, with its volume, and muted if it is: nothing
        pauses. Whether it moved any.
        """
        state = self.state
        output = state.filter_of(key)
        if output is None or output.sink is None:
            return False
        sink = sink_name(key)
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
                _LOGGER.warning(f"loudness of {key}: {stream.app} stays on the filter: {e}")
        return moved

    def _occupied(self, key: str) -> bool:
        sink = sink_name(key)
        return any(stream.sink == sink for stream in self.state.streams)

    async def _set(self, channel: str, values: Mapping[str, float]) -> None:
        """Sets controls of the running filter (`SWITCHES` or those of a profile, see `controls()`), by `pw-cli`."""
        pairs = " ".join(f'"{name}" {float(value)}' for name, value in values.items())
        await self._set_params(channel, sink_name(channel), pairs)
