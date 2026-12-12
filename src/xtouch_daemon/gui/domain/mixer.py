"""
The mixer (`xtouch-mixer`), without Qt: what each strip of the mixer shows (`mixer_strips`), joining the sound server
(`AudioState`, read by the mixer itself) with what the running daemon tells (`DaemonView`, from its live view: the
channels, their choices and even loudness, and which strip of the control surface shows what), and the cards
(`card_rows`).

A strip of the mixer is a row with the parts of a strip of the device: an LCD in a color, a fader with its meter, Mute,
buttons. The sections are
the daemon's channels (only while it runs), the applications that play, those that record, the outputs and the inputs.
A stream that a channel takes gets the color of that channel; a strip that the control surface shows right now gets
its number ("on strip 3").

See docs/development/design/mixer.md.
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from xtouch_daemon.audio.loudness import sink_name
from xtouch_daemon.audio.model import AudioState, Card, Device, Direction, Stream
from xtouch_daemon.gui.domain.looks import meter_leds
from xtouch_daemon.live.messages import ChannelView, Snapshot, StripState

MAX_VOLUME = 150
"""The end of a fader, in percent: above 100 % the sound server amplifies, as pavucontrol allows."""
LOUDNESS_PROFILES = ("music", "movies", "speech")
"""The profiles of even loudness (`config.loudness.Profile`), in the order the button steps through them."""
FILTER_SINK = sink_name("")
"""The start of the node name of a loudness filter's sink."""


class Section(StrEnum):
    CHANNELS = "channels"
    PLAYBACK = "playback"
    RECORDING = "recording"
    OUTPUTS = "outputs"
    INPUTS = "inputs"


SECTION_TITLES = {
    Section.CHANNELS: "Channels",
    Section.PLAYBACK: "Playback",
    Section.RECORDING: "Recording",
    Section.OUTPUTS: "Outputs",
    Section.INPUTS: "Inputs",
}
SECTION_TIPS = {
    Section.CHANNELS: "The channels of the daemon: what the strips of the control surface control",
    Section.PLAYBACK: "The applications that play sound",
    Section.RECORDING: "The applications that record",
    Section.OUTPUTS: "Headphones, speakers and other outputs",
    Section.INPUTS: "Microphones and other inputs",
}
EMPTY = {
    Section.CHANNELS: "No channel with a volume",
    Section.PLAYBACK: "Nothing plays",
    Section.RECORDING: "Nothing records",
    Section.OUTPUTS: "No output",
    Section.INPUTS: "No input",
}
"""What a section says while it has no strips."""
OLD_DAEMON_NOTE = "Restart the daemon to set the volume here"
"""What a channel of an older daemon says instead of its fader: the daemon tells no volume."""
IDLE_NOTE = "Idle: nothing to control right now"
"""What an idle channel says instead of its fader."""

COLORS = {
    Section.CHANNELS: "white",
    Section.PLAYBACK: "cyan",
    Section.RECORDING: "magenta",
    Section.OUTPUTS: "blue",
    Section.INPUTS: "red",
}
"""The backlight of a strip that no channel takes, by its section (names of `tokens.LCD_COLORS`)."""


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
    acts: bool = False
    """The daemon takes `Act` requests: the choices of the channels can be changed through it."""
    mixes: bool = False
    """
    The daemon tells the volume, Mute and even loudness of each channel and takes them as `Act` requests (`mix`). An
    older daemon tells only the choices: its channels show what the control surface shows, and only their choices
    can be changed.
    """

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
        """The channel that controls the output or input now."""
        return next((channel for channel in self.channels if node in channel.devices), None)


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
    return DaemonView(snapshot.channels, shown, snapshot.strips, "act" in features, "mix" in features)


# -- strips ---------------------------------------------------------------------------------------------------------


def _choices(pairs: Iterable[tuple[str, str]], current: str | None) -> tuple[list[dict[str, str]], int]:
    """A combo box: its entries (`value`, `text`) and the index of `current`, -1 while it is none of them."""
    pairs = list(pairs)
    items = [{"value": value, "text": text} for value, text in pairs]
    index = next((i for i, (value, _) in enumerate(pairs) if value == current), -1)
    return items, index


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
        "loudness": False,
        "loudnessProfile": "",
        "loudnessProfiles": [],
        "drag": "",
        "drop": "",
        "tip": "",
        "count": 0,
        "empty": "",
    }
    strip.update(values)
    return strip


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


def _stream_strip(audio: AudioState, stream: Stream, daemon: DaemonView | None) -> dict[str, Any]:
    outputs = [(device.name, device.description) for device in audio.outputs]
    targets, target = _choices(outputs, stream.sink)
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
        stream.app,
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
        drag="" if filtered else "stream",
        tip=f"{stream.app}: {stream.media}" if stream.media else stream.app,
        **_taken_by(channel),
        **_shown_on(daemon, *([channel.id] if channel else []), f"app:{stream.app}"),
    )


def _recording_strip(audio: AudioState, index: int, daemon: DaemonView | None) -> dict[str, Any]:
    capture = next(each for each in audio.captures if each.index == index)
    monitor = capture.direction == Direction.OUTPUT
    inputs = [(device.name, device.description) for device in audio.inputs]
    targets, target = _choices(inputs, None if monitor else capture.device)
    of = audio.device(Direction.OUTPUT, capture.device) if monitor and capture.device else None
    if of is not None:
        target_text = f"What {of.description} plays"
    else:
        target_text = targets[target]["text"] if target >= 0 else "Elsewhere"
    return _strip(
        Section.RECORDING,
        capture.app,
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
        drag="recording",
        tip=f"{capture.app}: {capture.media}" if capture.media else capture.app,
        **_shown_on(daemon, f"app:{capture.app}"),
    )


def _device_strip(audio: AudioState, device: Device, daemon: DaemonView | None) -> dict[str, Any]:
    output = device.direction == Direction.OUTPUT
    if output:
        users = sorted({stream.app for stream in audio.streams if stream.sink == device.name})
    else:
        users = sorted({c.app for c in audio.captures if c.device == device.name and c.direction == Direction.INPUT})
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
        **_taken_by(channel),
        **_shown_on(daemon, *([channel.id] if channel else []), f"device:{device.name}"),
    )


def _channel_strip(audio: AudioState, channel: ChannelView, daemon: DaemonView) -> dict[str, Any]:
    names = [stream.app for stream in audio.streams if stream.index in channel.streams]
    names += [device.description for device in (*audio.outputs, *audio.inputs) if device.name in channel.devices]
    names = list(dict.fromkeys(names))
    choices = [
        {
            "value": choice,
            "text": choice,
            "checked": choice == channel.choice,
            "enabled": daemon.acts and choice in channel.available,
            "tip": f"Switch {channel.id} to {choice}" if choice in channel.available else f"{choice} is not there",
        }
        for choice in channel.choices
    ]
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
    idle = channel.volume is None
    return _strip(
        Section.CHANNELS,
        channel.label or (lcd[0].strip() if lcd is not None else "") or channel.id,
        "tune-vertical-variant",
        subtitle="Idle: nothing to control right now" if idle else ", ".join(names),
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
        hasLoudness=channel.loudness is not None,
        loudness=bool(channel.loudness),
        loudnessProfile=channel.loudness_profile or "",
        loudnessProfiles=list(LOUDNESS_PROFILES) if channel.loudness is not None else [],
        tip=f"{channel.id}: {', '.join(names)}" if names else f"{channel.id}: nothing right now",
        **_shown_on(daemon, channel.id),
    )


def _playing(audio: AudioState) -> list[Stream]:
    """The streams of the section Playback: not the sounds of notifications, which are gone in a moment."""
    return [stream for stream in audio.streams if not stream.event]


def volume_text(percent: float) -> str:
    """
    A volume as the mixer writes it: percent, and the decibels of the sound server's cubic volume (60 dB per decade),
    e.g. `65 % · -11.2 dB`; `0 % · -inf dB` at 0.
    """
    if percent <= 0:
        return "0 % · -∞ dB"
    return f"{round(percent)} % · {60 * math.log10(percent / 100):+.1f} dB".replace("+0.0", "0.0")


def _mixes(channel: ChannelView, daemon: DaemonView) -> bool:
    """
    A channel the mixer shows: not Home Assistant's, not an empty strip. Of an older daemon, which tells neither
    their types nor their volumes, the channels with choices and those a strip of the control surface shows.
    """
    if not daemon.mixes:
        return bool(channel.choices) or channel.id in daemon.shown
    return channel.kind not in ("homeassistant", "empty")


def _header(section: Section, count: int) -> dict[str, Any]:
    return {
        **_finish(_strip(section, SECTION_TITLES[section], ""), False),
        "header": True,
        "count": count,
        "empty": "" if count else EMPTY[section],
        "tip": SECTION_TIPS[section],
    }


def _finish(strip: dict[str, Any], expanded: bool) -> dict[str, Any]:
    """
    What a row shows that comes from its other values: the dropdown of where it plays to or of the choices of a
    channel (`route*`), the tips of Mute and Default, and whether its details are open.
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
        "routeTip": tip,
        "expanded": expanded,
        "muteTip": ("Muted: click to unmute" if strip["muted"] else "Mute") if strip["hasVolume"] else strip["note"],
        "defaultTip": "The default: new sound goes here"
        if strip["isDefault"]
        else ("Make it the default input" if input_ else "Make it the default output"),
    }


def mixer_strips(
    audio: AudioState,
    daemon: DaemonView | None,
    hidden: frozenset[Section] = frozenset(),
    expanded: frozenset[str] = frozenset(),
) -> list[tuple[str, dict[str, Any]]]:
    """
    The strips of the sections shown, in order, each with a stable key: `c:` a channel, `s:` a stream, `r:` a
    recording, `o:`/`i:` an output or input. A section starts with a header (`h:<section>`); an empty one says so
    (`empty`). The strips of `expanded` show their details.
    """
    sections: list[tuple[Section, list[tuple[str, dict[str, Any]]]]] = []
    if daemon is not None:
        channels = [channel for channel in daemon.channels if _mixes(channel, daemon)]
        sections.append((Section.CHANNELS, [(f"c:{c.id}", _channel_strip(audio, c, daemon)) for c in channels]))
    sections += [
        (Section.PLAYBACK, [(f"s:{s.index}", _stream_strip(audio, s, daemon)) for s in _playing(audio)]),
        (Section.RECORDING, [(f"r:{c.index}", _recording_strip(audio, c.index, daemon)) for c in audio.captures]),
        (Section.OUTPUTS, [(f"o:{d.name}", _device_strip(audio, d, daemon)) for d in audio.outputs]),
        (Section.INPUTS, [(f"i:{d.name}", _device_strip(audio, d, daemon)) for d in audio.inputs]),
    ]
    rows: list[tuple[str, dict[str, Any]]] = []
    for section, strips in sections:
        if section not in hidden:
            rows.append((f"h:{section.value}", _header(section, len(strips))))
            rows.extend((key, _finish(strip, key in expanded)) for key, strip in strips)
    return rows


def section_items(audio: AudioState, daemon: DaemonView | None, hidden: frozenset[Section]) -> list[dict[str, Any]]:
    """The switches of the sections in the toolbar: `value`, `text`, `count` (in the tip), `checked`, `tip`."""
    counts = {
        Section.CHANNELS: len([c for c in daemon.channels if _mixes(c, daemon)]) if daemon is not None else 0,
        Section.PLAYBACK: len(_playing(audio)),
        Section.RECORDING: len(audio.captures),
        Section.OUTPUTS: len(audio.outputs),
        Section.INPUTS: len(audio.inputs),
    }
    return [
        {
            "value": section.value,
            "text": SECTION_TITLES[section],
            "count": counts[section],
            "checked": section not in hidden,
            "visible": section != Section.CHANNELS or daemon is not None,
            "tip": f"{'Hide' if section not in hidden else 'Show'} {_lower_first(SECTION_TIPS[section])}"
            f" ({counts[section]})",
        }
        for section in Section
    ]


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def card_rows(audio: AudioState) -> list[tuple[str, dict[str, Any]]]:
    """The sound cards with their profiles: `k:<card>`."""
    rows = []
    for card in audio.cards:
        profiles, profile = _profiles(card)
        devices = [d.description for d in (*audio.outputs, *audio.inputs) if d.card == card.name]
        rows.append(
            (
                f"k:{card.name}",
                {
                    "title": card.description or card.name,
                    "detail": ", ".join(devices) if devices else "No output or input in this profile",
                    "profiles": profiles,
                    "profile": profile,
                },
            )
        )
    return rows


def surface_strips(daemon: DaemonView | None, audio: AudioState) -> list[dict[str, Any]]:
    """
    The strips of the control surface as they show now, for the bar over the mixer, each with the key of the mixer's
    strip of what it shows ("" for none); none without a daemon.
    """
    if daemon is None:
        return []
    keys: dict[int, str] = {}
    for name, number in daemon.shown.items():
        key = _key_of(name, daemon, audio)
        if key:
            keys.setdefault(number, key)
    return [
        {
            "number": number,
            "color": strip.color,
            "top": strip.text[0],
            "bottom": strip.text[1],
            "meter": meter_leds(strip.meter),
            "muted": strip.leds.get("mute", "off") != "off",
            "key": keys.get(number, ""),
        }
        for number, strip in enumerate(daemon.strips, start=1)
    ]


def _key_of(name: str, daemon: DaemonView, audio: AudioState) -> str:
    """The key of the mixer's strip of what a slot shows: a channel, an application (its first stream), a device."""
    kind, _, rest = name.partition(":")
    if kind == "app":
        stream = next((s for s in _playing(audio) if s.app == rest), None)
        return f"s:{stream.index}" if stream is not None else ""
    if kind == "device":
        if audio.device(Direction.OUTPUT, rest) is not None:
            return f"o:{rest}"
        return f"i:{rest}" if audio.device(Direction.INPUT, rest) is not None else ""
    channel = daemon.channel(name)
    return f"c:{name}" if channel is not None and _mixes(channel, daemon) else ""
