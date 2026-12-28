"""
The mixer (`xtouch-mixer`), without Qt: what each strip of the mixer shows (`mixer_strips`), joining the sound server
(`AudioState`, read by the mixer itself) with what the running daemon tells (`DaemonView`, from its live view: the
channels, their choices and even loudness, and which strip of the control surface shows what).

A strip of the mixer is a row with the parts of a strip of the device: an LCD in a color, a fader with its meter, Mute,
buttons. The sections are
the daemon's channels (only while it runs), the applications that play, those that record, the outputs, the inputs,
and the sound cards with their profiles (`card_rows`).
A stream that a channel takes gets the color of that channel; a strip that the control surface shows right now gets
its number ("on strip 3").

See docs/development/design/mixer.md.
"""

import fnmatch
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any

from xtouch_daemon.audio.loudness import PROFILES, sink_name
from xtouch_daemon.audio.model import AudioFormat, AudioState, Card, Device, Direction, Stream
from xtouch_daemon.config.bindings import format_value
from xtouch_daemon.config.values import HideStreams, MeterSmoothing
from xtouch_daemon.gui.domain.boost_file import Keys, decibels_of
from xtouch_daemon.gui.domain.mixer_holds import Held
from xtouch_daemon.gui.domain.mixer_writes import FOLLOW_DEFAULT
from xtouch_daemon.live.messages import ChannelView, KeptApp, KnownDevice, Snapshot, StripState

MAX_VOLUME = 150
"""The end of a fader, in percent: above 100 % the sound server amplifies, as pavucontrol allows."""
UNITY = 100
"""The end of a fader while the volume above 100 % is off (see `volume_maximum`)."""
STRETCH = 25
"""A volume above the end of its bar stretches the bar to the next multiple of this (a tick of the bar)."""
LOUDNESS_PROFILES = PROFILES
"""The profiles of even loudness (`config.loudness.Profile`), in the order the button steps through them by default."""
FILTER_SINK = sink_name("")
"""The start of the node name of a loudness filter's sink."""


class Section(StrEnum):
    CHANNELS = "channels"
    PLAYBACK = "playback"
    RECORDING = "recording"
    OUTPUTS = "outputs"
    INPUTS = "inputs"
    CARDS = "cards"


SECTION_TITLES = {
    Section.CHANNELS: "Channels",
    Section.PLAYBACK: "Playback",
    Section.RECORDING: "Recording",
    Section.OUTPUTS: "Outputs",
    Section.INPUTS: "Inputs",
    Section.CARDS: "Sound cards",
}
SECTION_TIPS = {
    Section.CHANNELS: "The channels of the daemon: what the strips of the control surface control",
    Section.PLAYBACK: "The applications that play sound",
    Section.RECORDING: "The applications that record",
    Section.OUTPUTS: "Headphones, speakers and other outputs",
    Section.INPUTS: "Microphones and other inputs",
    Section.CARDS: "The sound cards and their profiles: which outputs and inputs each card has",
}
EMPTY = {
    Section.CHANNELS: "No channel with a volume",
    Section.PLAYBACK: "Nothing plays",
    Section.RECORDING: "Nothing records",
    Section.OUTPUTS: "No output",
    Section.INPUTS: "No input",
    Section.CARDS: "No sound card",
}
"""What a section says while it has no strips."""
OTHER_TITLES = {
    Section.PLAYBACK: "Playback",
    Section.RECORDING: "Recording",
    Section.OUTPUTS: "Other outputs",
    Section.INPUTS: "Other inputs",
}
"""
The sections of the rows no channel holds, while the channels hold the others (the tree). Playback isn't "other": `auto`
and the other pools show its applications on strips without a channel. Neither is Recording: a recording stands under a
channel only with the playback of its application, so mostly there is none it could be "other" than. Without a control
surface nothing is: its strips are what makes the channels the main thing, and the sections have their usual titles.
"""
OTHER_TIPS = {
    Section.PLAYBACK: "The applications that play and that no channel controls",
    Section.RECORDING: "The applications that record and that no channel controls",
    Section.OUTPUTS: "The outputs no channel controls",
    Section.INPUTS: "The inputs no channel controls",
}
GREY_TIP = ": grey while no strip shows them"
"""What the tip of Playback adds while a control surface is connected: without one, no row is grey."""
OTHER_EMPTY = "Nothing else plays"
"""What Playback says without rows while there are channels; the other sections don't show without rows."""
KINDS = {"s": "Playback", "a": "Playback", "r": "Recording", "o": "Output", "i": "Input"}
"""What a row under a channel is, by the start of its key, in the order they stand under it."""
OLD_DAEMON_NOTE = "Restart the daemon to set the volume here"
"""What a channel of an older daemon says instead of its fader: the daemon tells no volume."""
IDLE_NOTE = "Idle: nothing to control right now"
"""What an idle channel says instead of its fader."""
OLD_CUSTOM_NOTE = "Restart the daemon to control it here"
"""What a custom channel of an older daemon says instead of its fader: the daemon tells no value."""
BUTTON_NAMES = {"select": "Select", "rec": "Rec", "solo": "Solo", "mute": "Mute"}
"""The buttons of a custom channel, as the control surface prints them."""

COLORS = {
    Section.CHANNELS: "white",
    Section.PLAYBACK: "cyan",
    Section.RECORDING: "magenta",
    Section.OUTPUTS: "blue",
    Section.INPUTS: "red",
    Section.CARDS: "white",
}
"""The backlight of a strip that no channel takes, by its section (names of `tokens.LCD_COLORS`)."""
ALSA_APP = re.compile(r"(?:PipeWire ALSA|ALSA plug-in) \[(.+)\]")
"""The name the ALSA plugins of PipeWire and PulseAudio give a program that tells none, with the program in it."""
APART = frozenset({Section.CARDS})
"""
The sections of settings, not volumes, that the list sets apart: more room and a line across the list over their
heading (`apart`). Empty: they look like the other sections.
"""


# -- the daemon -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DaemonView:
    """What the mixer takes from the running daemon's live view."""

    channels: tuple[ChannelView, ...] = ()
    shown: Mapping[str, int] = field(default_factory=dict)
    """
    What the strips of the control surface show: what a slot names (a channel id, `app:<name>`, `device:<node>`) to
    the number of its strip (from 1).
    """
    strips: tuple[StripState, ...] = ()
    """The strips of the control surface as they show now."""
    connected: bool = True
    """
    Whether the control surface (or the virtual one) is connected. Without it the daemon still tells what the strips
    would show, but there is no strip to find: the rows have no number.
    """
    acts: bool = False
    """The daemon takes `Act` requests: the choices of the channels can be changed through it."""
    mixes: bool = False
    """
    The daemon tells the volume, Mute and even loudness of each channel and takes them as `Act` requests (`mix`). An
    older daemon tells only the choices: its channels show what the control surface shows, and only their choices
    can be changed.
    """
    known: tuple[KnownDevice, ...] = ()
    """The devices the daemon remembers (`KnownDevices`): what a choice that isn't there is, and its volume then."""
    customs: bool = False
    """The daemon tells the value, meter and buttons of its custom channels and takes them as `Act` (`custom`)."""
    hide_streams: HideStreams = "filters"
    """The streams the daemon takes for no applications (`behavior.hide_streams`): the mixer leaves them out too."""
    meter_smoothing: tuple[MeterSmoothing, float, float] = ("dips", 20.0, 0.05)
    """How the daemon's meters keep from flickering (see `Snapshot.meter_smoothing`): the mixer's do the same."""
    config: str = ""
    """The fingerprint of the configuration the daemon runs: a new one is a new `[boost]` for the mixer too."""
    kept: tuple[KeptApp, ...] | None = None
    """The applications without a stream the daemon still keeps; None for an older daemon (the mixer decides alone)."""

    def lcd_of(self, id: str) -> tuple[str, str] | None:
        """The two lines of the LCD of the strip of the control surface that shows the channel; None for none."""
        number = self.shown.get(id, 0)
        if 1 <= number <= len(self.strips):
            return self.strips[number - 1].text
        return None

    def channel(self, id: str) -> ChannelView | None:
        return next((channel for channel in self.channels if channel.id == id), None)

    def strip_of(self, *names: str) -> int:
        """The number of the strip that shows one of `names`, 0 for none."""
        return next((self.shown[name] for name in names if name in self.shown), 0)

    def color_of_strip(self, number: int) -> str:
        if 1 <= number <= len(self.strips):
            return self.strips[number - 1].color
        return "off"

    def stream_channel(self, index: int) -> ChannelView | None:
        """The channel that takes the stream."""
        return next((channel for channel in self.channels if index in channel.streams), None)

    def device_channel(self, node: str) -> ChannelView | None:
        """
        The channel of an output or input: the one that controls it now, else the first that has it as a choice. A
        device has one channel only, even if several have it as a choice.
        """
        return next((channel for channel in self.channels if node in channel.devices), None) or next(
            (channel for channel in self.channels if node in channel.choice_devices), None
        )


def daemon_view(snapshot: Snapshot | None) -> DaemonView | None:
    """What the mixer shows of the daemon; None without one."""
    if snapshot is None:
        return None
    shown: dict[str, int] = {}
    if snapshot.slots is not None:
        for slot in snapshot.slots.slots:
            for name in (slot.channel, slot.member):
                if name is not None:
                    shown.setdefault(name, slot.slot)
    features = snapshot.features
    return DaemonView(
        snapshot.channels,
        shown,
        snapshot.strips,
        snapshot.device,
        "act" in features,
        "mix" in features,
        customs="custom" in features,
        hide_streams=snapshot.hide_streams,
        meter_smoothing=snapshot.meter_smoothing,
        config=snapshot.config,
        kept=snapshot.slots.kept if "kept" in features and snapshot.slots is not None else None,
    )


# -- strips ---------------------------------------------------------------------------------------------------------


def _choices(pairs: Iterable[tuple[str, str]], current: str | None) -> tuple[list[dict[str, str]], int]:
    """A combo box: its entries (`value`, `text`) and the index of `current`, -1 while it is none of them."""
    pairs = list(pairs)
    items = [{"value": value, "text": text} for value, text in pairs]
    index = next((i for i, (value, _) in enumerate(pairs) if value == current), -1)
    return items, index


def app_title(app: str) -> str:
    """The name of an application in its row: the program alone of `PipeWire ALSA [program]`."""
    match = ALSA_APP.fullmatch(app)
    return match[1] if match is not None else app


def _strip(section: Section, title: str, icon: str, **values: Any) -> dict[str, Any]:
    """A strip with every value QML reads: the ones a kind has not are empty."""
    strip: dict[str, Any] = {
        "header": False,
        "section": section.value,
        "title": title,
        "detail": "",
        "icon": icon,
        "color": COLORS[section],
        "lit": True,
        "subtitle": "",
        "isInput": section in (Section.RECORDING, Section.INPUTS),
        "hasVolume": True,
        "volume": 0,
        "muted": False,
        "note": "",
        "hasBalance": False,
        "balance": 0.0,
        "targets": [],
        "target": -1,
        "targetText": "",
        "targetTip": "",
        "canDefault": False,
        "isDefault": False,
        "ports": [],
        "port": -1,
        "profiles": [],
        "profile": -1,
        "channel": "",
        "strip": 0,
        "stripColor": "off",
        "choices": [],
        "choosing": False,
        "hasLoudness": False,
        "loudnessInFile": False,
        "loudness": False,
        "loudnessProfile": "",
        "loudnessProfiles": [],
        "drag": "",
        "drop": "",
        "tip": "",
        "count": 0,
        "empty": "",
        "held": False,
        "holdSince": 0.0,
        "holdUntil": 0.0,
        "collapsed": False,
        "summary": "",
        "route": "",
        "links": [],
        "tree": "",
        "children": 0,
        "folded": False,
        "choiceOf": "",
        "canChoose": False,
        "device": "",
        "unavailable": False,
        "custom": False,
        "valueText": "",
        "valueFormat": "",
        "valueMin": 0.0,
        "valueMax": 1.0,
        "level": -1.0,
        "buttons": [],
        "maxVolume": 0,
        "minVolume": 0,
        "scaleEnd": 0,
        "hasChannels": False,
        "channels": [],
        "channelBars": [],
        "unlocked": False,
        "lockKey": "",
        "channelsText": "",
        "formatText": "",
        "formatTip": "",
        "hasBoost": False,
        "boost": 0,
        "boostNote": "",
        "boostTip": "",
        "routePinned": False,
        "card": False,
        "apart": False,
        "playPause": False,
    }
    strip.update(values)
    return strip


# -- the details of a row: the format, the volume of each channel, the end of the bar ---------------------------------

LAYOUTS = {1: "Mono", 2: "Stereo", 6: "5.1 surround", 8: "7.1 surround"}
"""The names of the usual numbers of channels."""
SAMPLES = {
    "U8": "8-bit",
    "ALAW": "A-law",
    "ULAW": "μ-law",
    "F32": "32-bit float",
    "S16": "16-bit integer",
    "S24": "24-bit integer",
    "S32": "32-bit integer",
    "S24_32": "24-bit integer",
}
"""What a sample format is, by its name without the byte order."""
POSITIONS = {"lfe": "Subwoofer", "mono": "Mono"}
"""The positions of channels whose names don't say it plainly."""


def format_text(format: AudioFormat | None) -> tuple[str, str]:
    """
    The format of a device or stream in words, and as `pactl` writes it short: `Stereo · 48 kHz · 32-bit float` and
    `2ch 48000Hz F32LE`; both empty for none.
    """
    if format is None:
        return "", ""
    layout = LAYOUTS.get(format.channels, f"{format.channels} channels")
    sample = format.sample
    kind = SAMPLES.get(sample.removesuffix("LE").removesuffix("BE"), sample)
    return f"{layout} · {format.rate / 1000:g} kHz · {kind}", f"{format.channels}ch {format.rate}Hz {sample}"


def position_name(position: str) -> str:
    """A channel by its position, as a row names it: `front-left` is `Front left`, `aux0` is `Aux 1`."""
    if position in POSITIONS:
        return POSITIONS[position]
    if position.startswith("aux") and position[3:].isdigit():
        return f"Aux {int(position[3:]) + 1}"
    return position.replace("-", " ").capitalize()


def volume_maximum(volume: float, top: int) -> int:
    """
    The end of a volume bar, in percent: `top`, unless the volume is above it, which stretches the bar to the next
    tick over it (`STRETCH`): the volume doesn't jump down, and the bar doesn't change with every percent.
    """
    if volume <= top:
        return top
    return math.ceil(volume / STRETCH) * STRETCH


def channel_volumes(channels: tuple[float, ...], index: int, percent: float, top: int) -> tuple[float, ...]:
    """The volume of each channel (1.0 is 100 %) with the one at `index` at `percent`, within 0 and `top` %."""
    if not 0 <= index < len(channels):
        return channels
    value = max(0.0, min(float(top), percent)) / 100
    return tuple(value if place == index else each for place, each in enumerate(channels))


def _channels(
    channels: tuple[float, ...], positions: tuple[str, ...], lock: str, unlocked: frozenset[str]
) -> dict[str, Any]:
    """The line Channels of the details: locked (the balance), or a bar per channel; none with one channel."""
    if len(channels) < 2 or len(channels) != len(positions):
        return {}
    return {
        "hasChannels": True,
        "channels": list(channels),
        "channelBars": [
            {"name": position_name(position), "volume": round(value * 100)}
            for value, position in zip(channels, positions, strict=True)
        ],
        "unlocked": lock in unlocked,
        "lockKey": lock,
        "channelsText": "Each on its own: the volume bar moves them together"
        if lock in unlocked
        else "Together: the balance sets left against right"
        if _sides(positions)
        else "Together: the volume bar moves them all",
    }


def _sides(positions: tuple[str, ...]) -> bool:
    """Whether the channels have a left and a right: a balance (as `PulseBackend` takes it)."""
    return any("left" in each for each in positions) and any("right" in each for each in positions)


def _format(format: AudioFormat | None) -> dict[str, Any]:
    text, tip = format_text(format)
    return {"formatText": text, "formatTip": tip}


def _lcd_line(muted: bool, detail: str, volume: int) -> str:
    """The second line of an LCD: Mute first, then what it plays, else the volume (as the device shows it)."""
    if muted:
        return "muted"
    return detail or f"{volume}%"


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


def _shown_on(daemon: DaemonView | None, *names: str) -> dict[str, Any]:
    """The badge of the strip of the control surface that shows it."""
    if daemon is None:
        return {}
    number = daemon.strip_of(*names)
    return {"strip": number, "stripColor": daemon.color_of_strip(number)} if number else {}


def _taken_by(channel: ChannelView | None) -> dict[str, Any]:
    """The name and color of the channel that takes it."""
    if channel is None:
        return {}
    return {"channel": channel.id, **({"color": channel.color} if channel.color not in ("", "off") else {})}


def _follow_choices(
    audio: AudioState, direction: Direction, current: str | None, pinned: bool | None
) -> tuple[list[dict[str, str]], int, bool]:
    """
    The dropdown of where a stream plays to (a recording records): the outputs, and first "Default · <the default
    output>" while the pins are known (`pinned` not None). Also whether it is pinned to the one it shows.
    """
    devices = [(device.name, device.description) for device in audio.devices(direction)]
    if pinned is None:
        targets, target = _choices(devices, current)
        return targets, target, False
    default = audio.device(direction, None)
    follow = (FOLLOW_DEFAULT, f"Default · {default.description}" if default is not None else "Default")
    targets, target = _choices([follow, *devices], current if pinned else FOLLOW_DEFAULT)
    return targets, target, pinned and target > 0


def _stream_strip(
    audio: AudioState, stream: Stream, daemon: DaemonView | None, unlocked: frozenset[str] = frozenset()
) -> dict[str, Any]:
    targets, target, pinned = _follow_choices(audio, Direction.OUTPUT, stream.sink, stream.pinned)
    channel = daemon.stream_channel(stream.index) if daemon is not None else None
    filtered = stream.sink is not None and stream.sink.startswith(FILTER_SINK)
    if filtered:
        # in a loudness filter: the daemon routes it, a move would be undone
        owner = (stream.sink or "").removeprefix(FILTER_SINK)
        target_text, tip = "Even loudness", f"Even loudness of {owner} routes it: switch that off to move it"
    else:
        target_text = targets[target]["text"] if target >= 0 else "Elsewhere"
        tip = "The output it plays to: pick another one, or drag the strip onto an output"
    return _strip(
        Section.PLAYBACK,
        app_title(stream.app),
        "play-circle-outline" if stream.playing else "pause-circle-outline",
        subtitle=stream.media,
        detail=_lcd_line(stream.muted, stream.media, stream.volume),
        lit=stream.playing,
        volume=stream.volume,
        muted=stream.muted,
        hasBalance=stream.balance is not None,
        balance=stream.balance or 0.0,
        targets=[] if filtered else targets,
        target=target,
        targetText=target_text,
        targetTip=tip,
        routePinned=pinned and not filtered,
        drag="" if filtered else "stream",
        route=f"o:{stream.sink}" if stream.sink and not filtered else "",
        tip=f"{app_title(stream.app)}: {stream.media}" if stream.media else app_title(stream.app),
        # its icon plays or pauses its media player (MPRIS), if it has one
        playPause=True,
        **_channels(stream.channels, stream.positions, f"app:{stream.app}", unlocked),
        **_format(stream.format),
        **_taken_by(channel),
        **_shown_on(daemon, *([channel.id] if channel else []), f"app:{stream.app}"),
    )


def _recording_strip(
    audio: AudioState, index: int, daemon: DaemonView | None, unlocked: frozenset[str] = frozenset()
) -> dict[str, Any]:
    capture = next(each for each in audio.captures if each.index == index)
    monitor = capture.direction == Direction.OUTPUT
    # what an output plays is no input: no "Default" for it
    targets, target, pinned = _follow_choices(
        audio, Direction.INPUT, None if monitor else capture.device, None if monitor else capture.pinned
    )
    of = audio.device(Direction.OUTPUT, capture.device) if monitor and capture.device else None
    # the daemon tells only the playback streams of a channel: a recording goes with the playback of its application
    # (the voice chat that plays and records)
    channel = next(
        (
            each
            for stream in audio.streams
            if stream.app == capture.app and daemon is not None
            if (each := daemon.stream_channel(stream.index)) is not None
        ),
        None,
    )
    if of is not None:
        target_text = f"What {of.description} plays"
    else:
        target_text = targets[target]["text"] if target >= 0 else "Elsewhere"
    return _strip(
        Section.RECORDING,
        app_title(capture.app),
        "record-circle-outline",
        subtitle=capture.media,
        detail=_lcd_line(capture.muted, capture.media, capture.volume),
        lit=capture.recording,
        volume=capture.volume,
        muted=capture.muted,
        targets=targets,
        target=target,
        targetText=target_text,
        targetTip="The input it records: pick another one, or drag the strip onto an input",
        routePinned=pinned,
        drag="recording",
        route=f"i:{capture.device}" if capture.device and not monitor else "",
        tip=f"{app_title(capture.app)}: {capture.media}" if capture.media else app_title(capture.app),
        **_channels(capture.channels, capture.positions, f"app:{capture.app}", unlocked),
        **_format(capture.format),
        **_taken_by(channel),
        **_shown_on(daemon, f"app:{capture.app}"),
    )


BOOST_NOTE = "The boost applies while the daemon runs."
"""What the details of a device say under its boost while no daemon runs."""


def _boost(device: Device, daemon: DaemonView | None, boosts: Mapping[Direction, Keys] | None) -> dict[str, Any]:
    """The boost of a device in its details (`[boost]` of the file), none while the mixer doesn't know the file."""
    if boosts is None:
        return {}
    decibels = decibels_of(boosts.get(device.direction, {}), device.name, device.description)
    table = "outputs" if device.direction == Direction.OUTPUT else "inputs"
    return {
        "hasBoost": True,
        "boost": round(decibels),
        "boostNote": "" if daemon is not None else BOOST_NOTE,
        "boostTip": f"Decibels it gets louder, with a limiter; 0 is none. Saved in [boost.{table}] of the file",
    }


def _device_strip(
    audio: AudioState,
    device: Device,
    daemon: DaemonView | None,
    unlocked: frozenset[str] = frozenset(),
    boosts: Mapping[Direction, Keys] | None = None,
) -> dict[str, Any]:
    output = device.direction == Direction.OUTPUT
    if output:
        users = sorted({app_title(stream.app) for stream in audio.streams if stream.sink == device.name})
    else:
        users = sorted(
            {app_title(c.app) for c in audio.captures if c.device == device.name and c.direction == Direction.INPUT}
        )
    # a port that is unplugged is no choice (most jacks can't tell, they stay), unless it is the one in use
    ports, port = _choices(
        [
            (p.name, p.description if p.available is not False else f"{p.description} (unplugged)")
            for p in device.ports
            if p.available is not False or p.name == device.port
        ],
        device.port,
    )
    profiles, profile = _profiles(audio.card(device.card))
    channel = daemon.device_channel(device.name) if daemon is not None else None
    if users:
        tip = f"{device.description}: {'plays' if output else 'records'} {', '.join(users)}"
    else:
        tip = f"{device.description}: {'nothing plays to it' if output else 'nothing records it'}"
    return _strip(
        Section.OUTPUTS if output else Section.INPUTS,
        device.description,
        _output_icon(device) if output else "microphone",
        subtitle=" · ".join(
            (["Default"] if audio.is_default(device) else [])
            + ([ports[port]["text"]] if len(ports) > 1 and port >= 0 else [])
        ),
        detail="muted" if device.muted else "",
        lit=device.running,
        volume=device.volume,
        muted=device.muted,
        hasBalance=device.balance is not None,
        balance=device.balance or 0.0,
        canDefault=True,
        isDefault=audio.is_default(device),
        # one port or profile is no choice
        ports=ports if len(ports) > 1 else [],
        port=port,
        profiles=profiles if len(profiles) > 1 else [],
        profile=profile,
        drop="stream" if output else "recording",
        tip=tip,
        **_channels(device.channels, device.positions, f"device:{device.name}", unlocked),
        **_format(device.format),
        **_boost(device, daemon, boosts),
        **_taken_by(channel),
        # a choice the channel doesn't control now isn't on its strip
        **_shown_on(
            daemon, *([channel.id] if channel and device.name in channel.devices else []), f"device:{device.name}"
        ),
    )


def choice_names(channel: ChannelView) -> dict[str, str]:
    """The name of each choice of a channel outside the LCD: its `long_label`, else its label."""
    longs = channel.choice_long_labels
    return {choice: (longs[i] if i < len(longs) else "") or choice for i, choice in enumerate(channel.choices)}


def _channel_strip(audio: AudioState, channel: ChannelView, daemon: DaemonView) -> dict[str, Any]:
    names = [app_title(stream.app) for stream in audio.streams if stream.index in channel.streams]
    names += [device.description for device in (*audio.outputs, *audio.inputs) if device.name in channel.devices]
    names = list(dict.fromkeys(names))
    long = choice_names(channel)
    choices = [
        {
            "value": choice,
            "text": long[choice],
            "checked": choice == channel.choice,
            "enabled": daemon.acts and choice in channel.available,
            "tip": f"Switch {channel.id} to {long[choice]}"
            if choice in channel.available
            else f"{long[choice]} is not there",
        }
        for choice in channel.choices
    ]
    chosen = long.get(channel.choice or "", channel.choice or "")
    lcd = daemon.lcd_of(channel.id)
    if not daemon.mixes:
        # an older daemon tells no volume: the channel shows what its strip of the control surface shows
        top, bottom = (lcd[0].strip(), lcd[1].strip()) if lcd is not None else ("", "")
        return _strip(
            Section.CHANNELS,
            top or channel.id,
            "tune-vertical-variant",
            subtitle=bottom,
            detail=bottom,
            lit=lcd is not None,
            hasVolume=False,
            note=OLD_DAEMON_NOTE,
            color=daemon.color_of_strip(daemon.strip_of(channel.id)) if lcd is not None else COLORS[Section.CHANNELS],
            channel=channel.id,
            choices=choices,
            choosing=channel.choosing,
            tip=channel.id,
            **_shown_on(daemon, channel.id),
        )
    if channel.kind == "custom":
        return _custom_strip(channel, daemon)
    idle = channel.volume is None
    return _strip(
        Section.CHANNELS,
        # its name in the configuration (its long label first): the label of a channel with choices names the choice,
        # its subtitle says it
        channel.channel_long_label
        or channel.name
        or channel.label
        or (lcd[0].strip() if lcd is not None else "")
        or channel.id,
        "tune-vertical-variant",
        subtitle="Idle: nothing to control right now" if idle else chosen or ", ".join(names),
        isInput=channel.kind == "input",
        detail="idle" if idle else _lcd_line(bool(channel.muted), channel.choice or "", channel.volume or 0),
        lit=not idle,
        hasVolume=not idle,
        volume=channel.volume or 0,
        muted=bool(channel.muted),
        note=IDLE_NOTE if idle else "",
        color=channel.color if channel.color not in ("", "off") else COLORS[Section.CHANNELS],
        channel=channel.id,
        choices=choices,
        choosing=channel.choosing,
        # every group of applications: switched on, one without `loudness` in the file gets it there
        hasLoudness=channel.kind == "apps" or channel.loudness is not None,
        loudnessInFile=channel.loudness is not None,
        loudness=bool(channel.loudness),
        loudnessProfile=channel.loudness_profile or "",
        loudnessProfiles=list(LOUDNESS_PROFILES) if channel.kind == "apps" or channel.loudness is not None else [],
        # where the fader of its strip ends, whatever the switch for volumes above 100 % says
        maxVolume=channel.max_volume,
        minVolume=channel.min_volume,
        tip=f"{channel.id}: {', '.join(names)}" if names else f"{channel.id}: nothing right now",
        **_shown_on(daemon, channel.id),
    )


def _custom_strip(channel: ChannelView, daemon: DaemonView) -> dict[str, Any]:
    """
    A custom channel (screen brightness, ...): no audio. Its fader sets its value through the daemon, in percent of
    its range; the text is the value in its `format`. Its meter is the level of its `meter`, and the buttons whose press
    does something are buttons of the row, lit as their LED.
    """
    known = channel.value is not None
    span = channel.value_max - channel.value_min
    fraction = (channel.value - channel.value_min) / span if channel.value is not None and span else 0.0
    buttons = [
        {
            "name": button.name,
            # its name in the configuration, else the one printed on the button
            "text": button.label or BUTTON_NAMES.get(button.name, button.name),
            "tip": f"{BUTTON_NAMES.get(button.name, button.name)}: {button.tip}" if button.tip else "",
            "on": button.led != "off",
        }
        for button in channel.buttons
    ]
    usable = known or bool(buttons)
    note = "" if usable else IDLE_NOTE if daemon.customs else OLD_CUSTOM_NOTE
    name = channel.channel_long_label or channel.name or channel.label or channel.id
    return _strip(
        Section.CHANNELS,
        name,
        "cog-outline",
        # what it is: the value stands at the right
        subtitle=(channel.description or "Custom · no sound") if usable else note,
        detail=channel.value_text,
        lit=usable,
        hasVolume=known,
        volume=round(max(0.0, min(1.0, fraction)) * 100),
        # percent of its range
        maxVolume=UNITY,
        note=note,
        color=channel.color if channel.color not in ("", "off") else COLORS[Section.CHANNELS],
        channel=channel.id,
        custom=True,
        valueText=channel.value_text,
        valueFormat=channel.value_format,
        valueMin=channel.value_min,
        valueMax=channel.value_max,
        level=channel.level if channel.level is not None else -1.0,
        buttons=buttons,
        tip=f"{channel.id}: {channel.description or 'no sound, programs of your own'}",
        **_shown_on(daemon, channel.id),
    )


def _playing(audio: AudioState) -> list[Stream]:
    """The streams of the section Playback: not the sounds of notifications, which are gone in a moment."""
    return [stream for stream in audio.streams if not stream.event]


def decibel_text(percent: float) -> str:
    """
    The decibels of a volume: of the sound server's cubic volume, 60 dB per decade, e.g. `−11.2 dB` at 65 %, `+10.6 dB`
    at 150 %, `0.0 dB` at 100 %, `−∞ dB` at 0 (with the minus sign, not a hyphen).
    """
    if percent <= 0:
        return "−∞ dB"
    text = f"{60 * math.log10(percent / 100):+.1f}".replace("-", "−")
    return ("0.0" if text in ("+0.0", "−0.0") else text) + " dB"


def custom_text(percent: float, row: Mapping[str, Any]) -> str:
    """
    The value of a custom channel's row at `percent` of its bar, as its `format` writes it: `0.3` to `1.0` at 50 %
    with `{value:.0%}` is `65%`. Without a format (an older daemon) the value it tells now; never decibels.
    """
    if not row["valueFormat"]:
        return str(row["valueText"])
    value = row["valueMin"] + percent / 100 * (row["valueMax"] - row["valueMin"])
    try:
        return format_value(row["valueFormat"], value)
    except ValueError, KeyError, IndexError:
        return str(row["valueText"])


def volume_text(percent: float) -> str:
    """A volume as the mixer writes it: percent, and its decibels (`decibel_text`), e.g. `65 % · −11.2 dB`."""
    return f"{max(0, round(percent))} % · {decibel_text(percent)}"


def _mixes(channel: ChannelView, daemon: DaemonView) -> bool:
    """
    A channel the mixer shows: not Home Assistant's, not an empty strip. Of an older daemon, which tells neither
    their types nor their volumes, the channels with choices and those a strip of the control surface shows.
    """
    if not daemon.mixes:
        return bool(channel.choices) or channel.id in daemon.shown
    return channel.kind not in ("homeassistant", "empty")


def _header(section: Section, count: int, collapsed: bool, summary: str) -> dict[str, Any]:
    return {
        **_finish(_strip(section, SECTION_TITLES[section], ""), False, True),
        "header": True,
        "apart": section in APART,
        "count": count,
        "empty": "" if count else EMPTY[section],
        "collapsed": collapsed and count > 0,
        "summary": summary if collapsed and count else "",
        "tip": f"{SECTION_TIPS[section]}: click to {'show' if collapsed else 'fold'} them"
        if count
        else SECTION_TIPS[section],
    }


def _summary(section: Section, strips: list[tuple[str, dict[str, Any]]], audio: AudioState) -> str:
    """What a folded section says in one line: the names of its rows, or the default output or input."""
    if section in (Section.OUTPUTS, Section.INPUTS):
        default = audio.device(Direction.OUTPUT if section == Section.OUTPUTS else Direction.INPUT, None)
        if default is not None:
            return f"Default: {default.description}"
    return ", ".join(dict.fromkeys(strip["title"] for _, strip in strips))


def app_rows(audio: AudioState, held: Iterable[Held]) -> dict[str, str]:
    """
    The rows of applications in Playback and the application of each: `s:` a stream that plays, `a:` one held after
    its stream went. A pause and a play change the key of its row (see `carry_expanded()`).
    """
    return {**{f"s:{s.index}": s.app for s in _playing(audio)}, **{f"a:{h.app}": h.app for h in held}}


def carry_expanded(expanded: frozenset[str], before: Mapping[str, str], now: Mapping[str, str]) -> frozenset[str]:
    """
    The open details after the rows of applications changed from `before` to `now` (`app_rows()`): a row that is new
    opens if a row of its application was open, e.g. when a paused video's stream ends and its held row takes over.
    """
    apps = {before[key] for key in expanded if key in before}
    return expanded | {key for key, app in now.items() if key not in before and app in apps}


def _held_strip(audio: AudioState, held: Held, daemon: DaemonView | None, home: str | None) -> dict[str, Any]:
    """
    An application whose stream went: its last stream, dim, why it stays, until when; its volume still works. It stays
    with the channel that had it (`home`): the daemon no longer tells that channel its stream.
    """
    strip = _stream_strip(audio, held.stream, daemon)
    channel = daemon.channel(home) if daemon is not None and home else None
    strip.update(_taken_by(channel))
    strip.update(
        icon="pause-circle-outline" if held.paused else "stop-circle-outline",
        # a paused player plays on; a stream that ended has none to ask
        playPause=held.paused,
        lit=False,
        targets=[],
        targetText="",
        routePinned=False,
        # its stream went: nothing to set per channel
        hasChannels=False,
        drag="",
        route="",
        held=True,
        holdSince=held.since,
        holdUntil=held.until,
        tip=f"{app_title(held.app)}: {'its player is paused' if held.paused else 'its stream ended'}; the row"
        " stays a while, and a volume set here goes to its next stream",
    )
    return strip


def _finish(strip: dict[str, Any], expanded: bool, above: bool) -> dict[str, Any]:
    """
    What a row shows that comes from its other values: the dropdown of where it plays to or of the choices of a
    channel (`route*`), the tips of Mute and Default, whether its details are open, and where its bar ends
    (`maxVolume`: a channel's own end, else 150 % or, without volumes `above` 100 %, 100 %).
    """
    route: dict[str, Any] = {"routeItems": [], "routeIndex": -1, "routeControl": "", "routeEnabled": False}
    if strip["choices"]:
        choices = strip["choices"]
        route = {
            "routeItems": [{"value": c["value"], "text": c["text"], "enabled": c["enabled"]} for c in choices],
            "routeIndex": next((i for i, c in enumerate(choices) if c["checked"]), -1),
            "routeControl": "choose",
            "routeEnabled": any(c["enabled"] for c in choices),
        }
        tip = f"The choice of {strip['channel']}: what its strip controls"
    elif strip["targetText"]:
        targets = strip["targets"]
        route = {
            "routeItems": targets or [{"value": "", "text": strip["targetText"]}],
            "routeIndex": strip["target"] if targets else 0,
            "routeControl": "target",
            "routeEnabled": bool(targets),
        }
        tip = strip["targetTip"]
    else:
        tip = ""
    input_ = strip["isInput"]
    return {
        **strip,
        **route,
        # how it looks: in use (something plays, the chosen output), ready but not in use, or out of reach
        "look": "unavailable" if strip["unavailable"] else "active" if strip["lit"] else "inactive",
        "routeTip": tip,
        "expanded": expanded,
        "maxVolume": volume_maximum(strip["volume"], strip["maxVolume"] or (MAX_VOLUME if above else UNITY)),
        "muteTip": ("Muted: click to unmute" if strip["muted"] else "Mute") if strip["hasVolume"] else strip["note"],
        "defaultTip": strip.get("defaultTip")
        or (
            "The default: new sound goes here"
            if strip["isDefault"]
            else ("Make it the default input" if input_ else "Make it the default output")
        ),
    }


def stream_homes(audio: AudioState, daemon: DaemonView | None, before: Mapping[str, str]) -> dict[str, str]:
    """
    The channel of each application, by its name: the channel of its streams now, else the one it had before. A held
    application (its stream went) stays under that channel.
    """
    homes = dict(before)
    if daemon is not None:
        for stream in audio.streams:
            channel = daemon.stream_channel(stream.index)
            if channel is not None:
                homes[stream.app] = channel.id
    return homes


def mixer_strips(  # noqa: PLR0913  # the state of the mixer's view, one argument per part
    audio: AudioState,
    daemon: DaemonView | None,
    collapsed: frozenset[Section] = frozenset(),
    expanded: frozenset[str] = frozenset(),
    held: tuple[Held, ...] = (),
    folded: frozenset[str] = frozenset(),
    homes: Mapping[str, str] | None = None,
    wanted: Mapping[str, tuple[int | None, bool | None]] | None = None,
    unlocked: frozenset[str] = frozenset(),
    above: bool = True,
    boosts: Mapping[Direction, Keys] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """
    The strips, in order, each with a stable key: `c:` a channel, `s:` a stream, `a:` an application the mixer holds
    after its stream went (`held`), `r:` a recording, `o:`/`i:` an output or input, `k:` a sound card (the last
    section). A section starts with a header (`h:<section>`); an empty one says so (`empty`), a folded one
    (`collapsed`) has no strips under it, and says what it has in one line (`summary`). The strips of `expanded` show
    their details.

    While the daemon has channels, they are a tree: under each channel the rows it holds (`tree`: `child`, the last one
    `last`; a channel with rows under it `parent`), playback first, then recording, its output and input; a channel of
    `folded` hides them; a choice whose device isn't there shows the volume and Mute set on it meanwhile (`wanted`,
    by its key). A channel that is its one output or input is a single row, that of the device (see `_merged`). The rows
    no channel holds go into the sections Playback, Recording and "Other ...", with a grey bar unless a strip shows
    them (without a control surface: no "Other", no grey); without rows, only Playback shows. Without channels,
    the sections stand flat, also the empty ones. Each row names the rows related to it (`links`): its channel and the
    rows of that channel, the output a stream plays to, the streams that play to an output (the same for recordings and
    inputs).

    The applications (`app:<name>`) and devices (`device:<node>`) of `unlocked` show a bar per channel in their
    details. Without volumes `above` 100 %, the bars of streams and devices end at 100 % (see `_finish`). The details
    of a device show its boost of `boosts` (the tables of `[boost]`), None: no boost.
    """
    homes = homes or {}
    if daemon is not None:
        daemon = _arrived(daemon, audio)
    channels = [channel for channel in daemon.channels if _mixes(channel, daemon)] if daemon is not None else []
    kinds: list[tuple[Section, list[tuple[str, dict[str, Any]]]]] = [
        (
            Section.PLAYBACK,
            [(f"s:{s.index}", _stream_strip(audio, s, daemon, unlocked)) for s in _playing(audio)]
            + [(f"a:{h.app}", _held_strip(audio, h, daemon, homes.get(h.app))) for h in held],
        ),
        (
            Section.RECORDING,
            [(f"r:{c.index}", _recording_strip(audio, c.index, daemon, unlocked)) for c in audio.captures],
        ),
        (
            Section.OUTPUTS,
            [(f"o:{d.name}", _device_strip(audio, d, daemon, unlocked, boosts)) for d in audio.outputs],
        ),
        (Section.INPUTS, [(f"i:{d.name}", _device_strip(audio, d, daemon, unlocked, boosts)) for d in audio.inputs]),
    ]
    rows: list[tuple[str, dict[str, Any]]] = []
    if daemon is not None and channels:
        sections = _tree(audio, daemon, channels, kinds, folded, wanted or {})
    else:
        sections = [(section, strips, SECTION_TITLES[section], EMPTY[section]) for section, strips in kinds]
        if daemon is not None:
            sections.insert(0, (Section.CHANNELS, [], SECTION_TITLES[Section.CHANNELS], EMPTY[Section.CHANNELS]))
    # the sound cards last: set up once, rarely changed
    sections.append((Section.CARDS, card_rows(audio), SECTION_TITLES[Section.CARDS], EMPTY[Section.CARDS]))
    for section, strips, title, empty in sections:
        folded_section = section in collapsed
        # the channels count themselves, not the rows under them
        counted = [(key, strip) for key, strip in strips if section != Section.CHANNELS or _is_channel(strip)]
        header = _header(section, len(counted), folded_section, _summary(section, counted, audio))
        if empty != EMPTY[section]:  # the rest beside the channels
            tip = OTHER_TIPS[section] if section in OTHER_TIPS else str(header["tip"])
            if section == Section.PLAYBACK and daemon is not None and daemon.connected:
                tip += GREY_TIP
            header.update(title=title, empty="" if strips else empty, tip=tip)
        rows.append((f"h:{section.value}", header))
        if not folded_section:
            rows.extend(scale_groups([(key, _finish(strip, key in expanded, above)) for key, strip in strips]))
    if daemon is not None and not daemon.connected:
        rows = [(key, {**row, "strip": 0, "stripColor": "off"}) for key, row in rows]
    return _linked(rows)


def _is_channel(row: Mapping[str, Any]) -> bool:
    """Whether the row is a channel (also one merged with its device), not a row under one or of another section."""
    return row["section"] == Section.CHANNELS.value


def scale_groups(rows: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
    """
    Where the bars of a group end (`scaleEnd`): at the highest `maxVolume` in it, so 100 % stands at the same place
    in each bar of the group and each bar takes only its own range. A group is a channel with the rows under it, or
    the rows of a section that no channel holds. One loud end (a choice up to 200 %) narrows only its own group. A
    custom channel's bar is a share of its value, no volume: a group of its own.
    """
    groups: list[list[tuple[str, dict[str, Any]]]] = []
    for key, row in rows:
        if not groups or _is_channel(row):
            groups.append([])
        groups[-1].append((key, row))
    out: list[tuple[str, dict[str, Any]]] = []
    for group in groups:
        end = max(row["maxVolume"] for _, row in group)
        out += [(key, {**row, "scaleEnd": row["maxVolume"] if row["custom"] else end}) for key, row in group]
    return out


def _arrived(daemon: DaemonView, audio: AudioState) -> DaemonView:
    """
    The daemon, with the devices of its choices that came before it told them: a card that switches profile brings
    the device of the new choice a moment before the daemon's next snapshot names it. Without this, the device
    would show under "Other outputs" for that moment, then jump under its channel.
    """
    channels = []
    for channel in daemon.channels:
        if not channel.choice_devices or all(channel.choice_devices):
            channels.append(channel)
            continue
        devices = audio.inputs if channel.kind == "input" else audio.outputs
        taken = set(channel.choice_devices)
        nodes = list(channel.choice_devices)
        for place, node in enumerate(nodes):
            pattern = channel.choice_patterns[place] if place < len(channel.choice_patterns) else ""
            if node or not pattern:
                continue
            found = next((d.name for d in devices if d.name not in taken and d.matches(pattern)), "")
            if found:
                nodes[place] = found
                taken.add(found)
        channels.append(replace(channel, choice_devices=tuple(nodes)))
    return replace(daemon, channels=tuple(channels))


def _tree(
    audio: AudioState,
    daemon: DaemonView,
    channels: list[ChannelView],
    kinds: list[tuple[Section, list[tuple[str, dict[str, Any]]]]],
    folded: frozenset[str],
    wanted: Mapping[str, tuple[int | None, bool | None]],
) -> list[tuple[Section, list[tuple[str, dict[str, Any]]], str, str]]:
    """The section Channels with the rows of each channel under it, and the sections of the rest."""
    ids = {channel.id for channel in channels}
    under: dict[str, list[tuple[str, dict[str, Any]]]] = {channel.id: [] for channel in channels}
    others: list[tuple[Section, list[tuple[str, dict[str, Any]]], str, str]] = []
    titles = OTHER_TITLES if daemon.connected else SECTION_TITLES
    for section, strips in kinds:
        rest = []
        for key, strip in strips:
            if strip["channel"] in ids:
                under[strip["channel"]].append((key, strip))
            else:
                # no channel and no strip has it: grey. One that a pool shows on a strip keeps the color of its section,
                # as do all without a control surface
                rest.append((key, {**strip, "color": ""} if daemon.connected and not strip["strip"] else strip))
        # an empty section of the rest says nothing; Playback stays, or the list would jump with each start and stop
        if rest or section == Section.PLAYBACK:
            others.append((section, rest, titles[section], OTHER_EMPTY))
    tree: list[tuple[str, dict[str, Any]]] = []
    for channel in channels:
        children = _children(audio, channel, under[channel.id], daemon, wanted)
        shut = channel.id in folded
        strip = _channel_strip(audio, channel, daemon)
        if channel.kind != "custom":
            # active while it is in use, not while it merely is there: something plays or records through it, or it
            # is the default output
            default = channel.kind == "output" and audio.default_output in channel.devices
            strip["lit"] = strip["lit"] and (default or any(child["lit"] for _, child in children))
        if _is_its_device(channel, children, daemon):
            tree.append(_merged(channel, strip, children[0]))
            continue
        strip.update(tree="parent" if children and not shut else "", children=len(children), folded=shut)
        tree.append((f"c:{channel.id}", strip))
        if not shut:
            tree += [
                (key, {**child, "tree": "last" if place == len(children) - 1 else "child"})
                for place, (key, child) in enumerate(children)
            ]
    return [(Section.CHANNELS, tree, SECTION_TITLES[Section.CHANNELS], EMPTY[Section.CHANNELS]), *others]


def _is_its_device(channel: ChannelView, children: list[tuple[str, dict[str, Any]]], daemon: DaemonView) -> bool:
    """Whether the channel is nothing but one output or input: its row and the one under it would say the same twice."""
    return (
        daemon.mixes
        and channel.kind in ("output", "input")
        and channel.volume is not None
        and channel.loudness is None
        and not channel.choices
        and len(children) == 1
        and children[0][0][0] in "oi"
    )


def _merged(
    channel: ChannelView, strip: dict[str, Any], child: tuple[str, dict[str, Any]]
) -> tuple[str, dict[str, Any]]:
    """
    One row for a channel and its only device: the row of the device, with its key, Default, port and boost, under the
    name of the channel and with the range of its fader. Its changes go to the sound server, and the daemon follows.
    """
    key, device = child
    # "Output · Default" under a channel: here the name of the device says what it is
    _, _, state = device["subtitle"].partition(" · ")
    return key, {
        **device,
        "section": strip["section"],
        "title": strip["title"],
        "subtitle": " · ".join(filter(None, (device["title"], state))),
        "color": strip["color"],
        "lit": strip["lit"],
        "maxVolume": strip["maxVolume"],
        "minVolume": strip["minVolume"],
    }


def _children(
    audio: AudioState,
    channel: ChannelView,
    rows: list[tuple[str, dict[str, Any]]],
    daemon: DaemonView,
    wanted: Mapping[str, tuple[int | None, bool | None]],
) -> list[tuple[str, dict[str, Any]]]:
    """
    The rows under a channel, each with what it is in its subtitle: its applications, then its output or input. A
    channel with choices has a row per choice instead, in their order, keyed by the choice (`x:<channel>:<choice>`),
    so a row stays in place when the channel switches: see `_choice_strip`.
    """

    def kind(key: str, row: dict[str, Any], what: str = "") -> tuple[str, dict[str, Any]]:
        what = what or KINDS[key[0]]
        # a stream named as its kind (Brave's "Playback") says it once
        said = row["subtitle"] and row["subtitle"].casefold() != what.casefold()
        return key, {**row, "subtitle": f"{what} · {row['subtitle']}" if said else what}

    apps = [kind(key, row) for key, row in rows if key[0] not in "oi"]
    devices = {key[2:]: (key, row) for key, row in rows if key[0] in "oi"}
    if not channel.choice_devices:
        # without choices, or a daemon that doesn't tell their devices: the device it controls
        return apps + [kind(key, row) for key, row in devices.values()]
    choices = []
    for place, label in enumerate(channel.choices):
        key = f"x:{channel.id}:{label}"
        node = channel.choice_devices[place] if place < len(channel.choice_devices) else ""
        device = devices.get(node) if node else None
        choices.append((key, _choice_strip(audio, channel, place, device, daemon, wanted.get(key))))
    return apps + choices


def _choice_strip(
    audio: AudioState,
    channel: ChannelView,
    place: int,
    device: tuple[str, dict[str, Any]] | None,
    daemon: DaemonView,
    wanted: tuple[int | None, bool | None] | None,
) -> dict[str, Any]:
    """
    A choice of a channel, as a whole row whatever it is. While its output or input is there, the row of that device
    (`device`: its key, which the changes of the row go to), live. While it isn't (another profile of the card, Buds
    that are off), the volume and Mute it had last, from the devices the daemon remembers: a change waits for the
    device (`wanted`). A choice that shares its device with another one, on another port, has no volume to show until
    the device is on its port. Its Default check switches the channel to it (`choose`), as Select does.
    """
    label = channel.choices[place]
    port = channel.choice_ports[place] if place < len(channel.choice_ports) else ""
    if device is not None and port:
        direction_of = Direction.INPUT if channel.kind == "input" else Direction.OUTPUT
        shared = audio.device(direction_of, device[0][2:])
        on_port = shared is not None and shared.port == port
    else:
        on_port = True
    active = device is not None and device[0][2:] in channel.devices and on_port
    there = label in channel.available
    owner = channel.name or channel.id
    choose = {
        "choiceOf": f"c:{channel.id}",
        "canDefault": active or (there and daemon.acts),
        "isDefault": active,
        "canChoose": there and not active and daemon.acts,
        "defaultTip": f"{owner} plays here"
        if active
        else f"Switch {owner} to {label}"
        if there
        else f"{label} isn't connected",
    }
    if device is not None and not on_port:
        # another port of a device plays: its volume and meter are those of that port, not of this choice
        return _strip(
            Section.INPUTS if channel.kind == "input" else Section.OUTPUTS,
            label,
            device[1]["icon"],
            subtitle=f"Not active · {device[1]['title']}",
            lit=False,
            hasVolume=False,
            note=f"Switch {owner} to {label} to set its volume",
            tip=f"{label}: a choice of {owner}, another port of {device[1]['title']}",
            **choose,
            **_taken_by(channel),
        )
    if device is not None:
        key, row = device
        # the chosen output is the active one, sound or not; the chosen input only while something records it
        lit = active and (channel.kind != "input" or row["lit"])
        state = "Active" if lit else "Chosen" if active else "Not active"
        return {
            **row,
            **choose,
            "title": label,
            "subtitle": f"{state} · {row['title']}",
            "lit": lit,
            "device": key,
        }
    pattern = channel.choice_patterns[place] if place < len(channel.choice_patterns) else ""
    direction = "input" if channel.kind == "input" else "output"
    known = next((each for each in daemon.known if each.direction == direction and _known_matches(each, pattern)), None)
    volume, muted = wanted or (None, None)
    if volume is None and known is not None:
        volume = known.volume
    if muted is None and known is not None:
        muted = known.muted
    # there without its device: the device comes with another profile of its sound card
    reason = "switches the card's profile" if there else "not connected"
    output = channel.kind != "input"
    return _strip(
        Section.OUTPUTS if output else Section.INPUTS,
        label,
        "speaker" if output else "microphone",
        subtitle=" · ".join(
            ["Not active" if there else "Not connected", *([known.description] if known is not None else [])]
        ),
        lit=False,
        unavailable=not there,
        hasVolume=there and volume is not None,
        volume=volume or 0,
        muted=bool(muted),
        note=f"{label} isn't connected"
        if not there
        else ""
        if volume is not None
        else f"{label} isn't there and its volume isn't known yet",
        tip=f"{label}: a choice of {owner} ({reason}); a volume set here goes to it when it is there",
        **choose,
        **_taken_by(channel),
    )


def _known_matches(device: KnownDevice, pattern: str) -> bool:
    """As `Device.matches`: by node name or description, with wildcards."""
    if not pattern:
        return False
    if "*" in pattern or "?" in pattern:
        return fnmatch.fnmatchcase(device.name, pattern) or fnmatch.fnmatchcase(device.description, pattern)
    return pattern in (device.name, device.description)


def _linked(rows: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
    """The rows, each with the keys of the rows related to it (`links`, see `mixer_strips`)."""
    groups: dict[str, list[str]] = {}
    users: dict[str, list[str]] = {}
    for key, row in rows:
        if row["header"]:
            continue
        if row["channel"]:
            groups.setdefault(row["channel"], []).append(key)
        if row["route"]:
            users.setdefault(row["route"], []).append(key)
    linked = []
    for key, row in rows:
        if row["header"]:
            linked.append((key, row))
            continue
        related = [*groups.get(row["channel"], []), *([row["route"]] if row["route"] else []), *users.get(key, [])]
        linked.append((key, {**row, "links": [each for each in dict.fromkeys(related) if each != key]}))
    return linked


CARD_KINDS = ("alsa_card.pci-", "alsa_card.usb-", "bluez_card.")
"""The kinds of sound cards in the order of the section Sound cards, by the start of their names: built into the
computer, USB, Bluetooth; others after them."""


def _card_order(card: Card) -> tuple[int, str]:
    """Built in, USB, Bluetooth, the others; by title within each: the order doesn't change with a replug."""
    kind = next((i for i, start in enumerate(CARD_KINDS) if card.name.startswith(start)), len(CARD_KINDS))
    return kind, (card.description or card.name).casefold()


def card_rows(audio: AudioState) -> list[tuple[str, dict[str, Any]]]:
    """
    The rows of the section Sound cards (`card`), `k:<card>`: its outputs and inputs in the profile it is in now, and
    its profiles to choose from (`pick` "profile").
    """
    rows = []
    for card in sorted(audio.cards, key=_card_order):
        profiles, profile = _profiles(card)
        title = card.description or card.name
        # a device named as its card (one output of a Bluetooth headset): by what it is, not the title again
        devices = [
            d.description if d.description != title else d.direction.value.capitalize()
            for d in (*audio.outputs, *audio.inputs)
            if d.card == card.name
        ]
        rows.append(
            (
                f"k:{card.name}",
                _strip(
                    Section.CARDS,
                    title,
                    "expansion-card-variant",
                    subtitle=" · ".join(dict.fromkeys(devices)) if devices else "No output or input in this profile",
                    hasVolume=False,
                    profiles=profiles,
                    profile=profile,
                    card=True,
                    tip=f"{title}: its profile decides which outputs and inputs it has",
                ),
            )
        )
    return rows
