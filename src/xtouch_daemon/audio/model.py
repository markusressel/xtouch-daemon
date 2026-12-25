"""
A snapshot of the audio system, as far as the strips need it: the output and input devices, the playback and
recording streams of applications, and the defaults. Immutable, so every strip sees the same consistent state.
"""

import fnmatch
from dataclasses import dataclass, field
from enum import StrEnum


def gain_of(volume: int, fraction: float | None, muted: bool) -> float:
    """
    What the sound server multiplies the amplitude of the audio with: the cube of the volume (PulseAudio's volume
    scale, which pipewire-pulse turns into PipeWire's linear channel volumes), 0 while muted.
    """
    if muted:
        return 0.0
    return (volume / 100 if fraction is None else fraction) ** 3


class Direction(StrEnum):
    OUTPUT = "output"
    INPUT = "input"


@dataclass(frozen=True)
class Port:
    """A port of an output or an input: where the sound goes on the card, e.g. the headphone jack or line out."""

    name: str
    """E.g. `analog-output-headphones`."""
    description: str
    """E.g. `Headphones`."""
    available: bool | None = None
    """Whether something is plugged in; None while the card can't tell."""

    def matches(self, name: str) -> bool:
        """By name or description; `*` and `?` are wildcards."""
        return device_matches(self.name, self.description, name)


@dataclass(frozen=True)
class AudioFormat:
    """The format of the audio of a device or a stream (PulseAudio's sample spec), e.g. 2 channels at 48 kHz."""

    channels: int
    rate: int
    """Samples a second, e.g. 48000."""
    sample: str
    """The format of a sample as PulseAudio names it short, e.g. `F32LE`, `S16LE`, `S24_32LE`."""


@dataclass(frozen=True)
class Device:
    """An output (a sink) or an input (a source) of the sound server."""

    name: str
    """The node name, e.g. `alsa_output.pci-0000_11_00.4.analog-stereo`: stable across restarts."""
    description: str
    direction: Direction
    volume: int
    """Percent, the loudest channel."""
    muted: bool
    running: bool
    """Whether audio flows: something plays to the output or records from the input."""
    card: str | None = None
    """The name of the sound card it belongs to (its profile decides which devices it has), None for others."""
    balance: float | None = None
    """-1 (only left) .. 0 (centered) .. 1 (only right); None without left and right channels (mono)."""
    fraction: float | None = None
    """The volume of the loudest channel, not rounded: 1.0 is 100 %. None: `volume`."""
    ports: tuple[Port, ...] = ()
    port: str | None = None
    """The name of the active port, None without ports."""
    channels: tuple[float, ...] = ()
    """The volume of each channel, not rounded (1.0 is 100 %), in the order of `positions`."""
    positions: tuple[str, ...] = ()
    """The position of each channel as PulseAudio names it, e.g. `front-left`, `mono`, `lfe`."""
    format: AudioFormat | None = None
    serial: int | None = None
    """The PipeWire `object.serial` of its node: what a stream pinned to it names (`audio.pins`)."""
    node: int | None = None
    """The PipeWire id of its node (`object.id`)."""
    boost: float | None = None
    """
    Decibels its boost adds (`audio.boost`), None without one: those it started with (a change of `[boost]` while
    it runs applies at once, but its sink keeps telling those). The volume, Mute, balance, channels, `serial` and
    `node` are then those of the sink or source of the boost, which the applications play to or record from.
    """
    boost_node: str | None = None
    """
    The node name of the sink (of an output) or source (of an input) of its boost: what applications play to or record
    from, and what its meter captures. None without a boost.
    """

    def port_matching(self, name: str) -> Port | None:
        """The port of a name or description (see `Port.matches`), the active one first."""
        found = [port for port in self.ports if port.matches(name)]
        return next((port for port in found if port.name == self.port), None) or next(iter(found), None)

    @property
    def gain(self) -> float:
        """What the device multiplies the amplitude of its audio with: its volume and Mute (see `gain_of()`)."""
        return gain_of(self.volume, self.fraction, self.muted)

    @property
    def endpoint(self) -> str:
        """The node name applications play to or record from: the sink or source of its boost, else its own."""
        return self.boost_node or self.name

    def matches(self, name: str) -> bool:
        """
        By node name or description; `*` and `?` are wildcards (e.g. `bluez_output.*`, every Bluetooth output). The
        node name of the sink or source of its boost names it too.
        """
        return device_matches(self.name, self.description, name) or (
            self.boost_node is not None and name == self.boost_node
        )


def device_matches(node_name: str, description: str, name: str) -> bool:
    """Whether `name` names a device of the node name and description (see `Device.matches`)."""
    if "*" in name or "?" in name:
        return fnmatch.fnmatchcase(node_name, name) or fnmatch.fnmatchcase(description, name)
    return name in (node_name, description)


@dataclass(frozen=True)
class Boost:
    """
    A boost of an output or an input (`audio.boost`) as the sound server has it, with what the boosted device hides:
    its own volume and Mute, and the streams that play to it (or recordings that record it) past the boost.
    """

    direction: Direction
    device: str
    """The node name of the output or input."""
    node: str
    """The node name of the sink (of an output) or source (of an input) of the boost."""
    volume: int
    """The volume of the device itself, in percent: held at 100."""
    muted: bool
    """Whether the device itself is muted: held unmuted."""
    default: bool
    """Whether the device itself is the default (not the sink or source of its boost)."""
    streams: tuple[int, ...] = ()
    """
    The streams of applications that play to the output itself (the recordings of the input itself), past the boost.
    """
    boosted: tuple[int, ...] = ()
    """
    The streams that play to the sink of the boost (of applications and of loudness filters), or the recordings of
    its source.
    """
    filters: tuple[int, ...] = ()
    """The streams of loudness filters that play to the output itself: they follow the default output to the boost."""


class NodeKind(StrEnum):
    LOUDNESS = "loudness"
    """The sink of a loudness filter (`audio.loudness`)."""
    BOOST = "boost"
    """The sink or source of a boost (`audio.boost`)."""
    HOLD = "hold"
    """The hold sink of a profile switch (`PulseBackend.set_card_profile`)."""


@dataclass(frozen=True)
class OwnNode:
    """
    A node the daemon makes in the sound server, as the sound server has it, for `audio.reconcile`: also one that a
    daemon before left behind, and each of two with the same name.
    """

    kind: NodeKind
    name: str
    """Its node name."""
    pid: int | None
    """
    The process it is of: of a filter the process of its client as PipeWire checked it (`pipewire.sec.pid`, the
    `pipewire` that runs it), of the hold sink its `xtouch.hold.pid`. None when the sound server doesn't tell.
    """
    index: int = -1
    """Its index, of the sink or source: two nodes of one name have two."""
    direction: Direction = Direction.OUTPUT
    """A sink (an output) or a source (an input)."""
    streams: tuple[int, ...] = ()
    """The streams that play to it (of a sink), or the recordings that record it (of a source), by index."""
    device: str | None = None
    """The device a boost's node boosts."""
    module: int | None = None
    """The module that has it (the hold sink's): unloading the module ends the node."""


@dataclass(frozen=True)
class Profile:
    """A profile of a sound card: which outputs and inputs it has, e.g. analog or digital (S/PDIF) output."""

    name: str
    """E.g. `output:iec958-stereo+input:analog-stereo`."""
    description: str
    """E.g. `Digital Stereo (IEC958) Output + Analog Stereo Input`."""
    available: bool = True
    """False while it can't work, e.g. the HDMI output of a screen that is off."""

    def matches(self, name: str) -> bool:
        return name in (self.name, self.description)


@dataclass(frozen=True)
class Card:
    """A sound card: one of its profiles is active."""

    name: str
    """E.g. `alsa_card.pci-0000_11_00.4`."""
    profile: str
    """The name of the active profile."""
    profiles: tuple[Profile, ...] = ()
    description: str = ""
    """E.g. `Family 17h/19h HD Audio Controller`."""

    def matches(self, name: str) -> bool:
        """By name or description; `*` and `?` are wildcards (like `Device.matches`)."""
        names = (self.name, self.description) if self.description else (self.name,)
        if "*" in name or "?" in name:
            return any(fnmatch.fnmatchcase(value, name) for value in names)
        return name in names

    def profile_named(self, name: str) -> Profile | None:
        """A profile by its name or description."""
        return next((profile for profile in self.profiles if profile.matches(name)), None)


@dataclass(frozen=True)
class Stream:
    """A playback stream of an application (a PulseAudio "sink input")."""

    index: int
    app: str
    """The name of the application (`application.name`), or its binary."""
    binary: str
    volume: int
    """Percent, the loudest channel."""
    muted: bool
    corked: bool
    """Paused by the application: no audio flows."""
    balance: float | None = None
    """-1 (only left) .. 0 (centered) .. 1 (only right); None without left and right channels (mono)."""
    pid: int | None = None
    """The process that plays it (`application.process.id`)."""
    fraction: float | None = None
    """The volume of the loudest channel, not rounded: 1.0 is 100 %. None: `volume`."""
    sink: str | None = None
    """The node name of the output it plays to; None while it is not known."""
    loudness: str | None = None
    """
    The channel whose loudness filter (`audio.loudness`) this stream is the output of: what plays through the filter
    comes out of it. None for the stream of an application.
    """
    media: str = ""
    """What it plays, as the application names it (`media.name`), e.g. `YouTube – lofi beats`."""
    event: bool = False
    """A notification or event sound (`media.role` event or notification, or an `event.id`): gone in a moment."""
    channels: tuple[float, ...] = ()
    """The volume of each channel, not rounded (1.0 is 100 %), in the order of `positions`."""
    positions: tuple[str, ...] = ()
    """The position of each channel as PulseAudio names it, e.g. `front-left`."""
    format: AudioFormat | None = None
    node: int | None = None
    """The PipeWire id of its node (`object.id`): the subject of its pin (`audio.pins`)."""
    serial: int | None = None
    """The PipeWire `object.serial` of its node: another node may get its id later, never its serial."""
    pinned: bool | None = None
    """
    Whether it is pinned to its output; False: it follows the default output. None while that isn't known (no
    PipeWire metadata, see `audio.pins`).
    """
    ready: bool = True
    """
    Whether its volume is known. A new stream reads 0 % for a moment, until WirePlumber gave it the volume saved for
    its application (no channels at all, or channels at 0, see `audio.restore`): not the volume it gets.
    """

    @property
    def playing(self) -> bool:
        return not self.corked

    @property
    def gain(self) -> float:
        """What the stream multiplies the amplitude of its audio with: its volume and Mute (see `gain_of()`)."""
        return gain_of(self.volume, self.fraction, self.muted)

    def matches(self, patterns: tuple[str, ...]) -> bool:
        """Whether the application name or binary contains one of the patterns (ignoring case)."""
        return _app_matches(self.app, self.binary, patterns)


@dataclass(frozen=True)
class Capture:
    """
    A recording stream of an application (a PulseAudio "source output"). Passive ones, which only show a level
    (the meters of this daemon, pavucontrol's), are not captures here: they don't use the device.
    """

    index: int
    app: str
    binary: str
    device: str | None
    """The node name of the input it records, or of the output whose monitor it records; None for anything else."""
    direction: Direction | None
    corked: bool
    volume: int = 100
    """Percent, the loudest channel."""
    muted: bool = False
    media: str = ""
    """What it records, as the application names it (`media.name`)."""
    channels: tuple[float, ...] = ()
    """The volume of each channel, not rounded (1.0 is 100 %), in the order of `positions`."""
    positions: tuple[str, ...] = ()
    format: AudioFormat | None = None
    node: int | None = None
    """The PipeWire id of its node (`object.id`): the subject of its pin (`audio.pins`)."""
    pinned: bool | None = None
    """Whether it is pinned to its input; False: it follows the default input. None while that isn't known."""

    @property
    def recording(self) -> bool:
        return not self.corked

    def matches(self, patterns: tuple[str, ...]) -> bool:
        """Whether the application name or binary contains one of the patterns (ignoring case)."""
        return _app_matches(self.app, self.binary, patterns)


def _app_matches(app: str, binary: str, patterns: tuple[str, ...]) -> bool:
    values = [value.lower() for value in (app, binary) if value]
    return any(pattern.lower() in value for pattern in patterns for value in values)


@dataclass(frozen=True)
class AudioState:
    outputs: tuple[Device, ...] = ()
    inputs: tuple[Device, ...] = ()
    streams: tuple[Stream, ...] = ()
    """The streams of the applications; not those of the loudness filters (`filters`)."""
    captures: tuple[Capture, ...] = ()
    cards: tuple[Card, ...] = ()
    default_output: str | None = None
    default_input: str | None = None
    connected: bool = field(default=True)
    """False while the sound server is not reachable: everything else is empty then."""
    filters: tuple[Stream, ...] = ()
    """
    The output streams of the loudness filters of channels (`audio.loudness`). Their sinks are not among `outputs`:
    neither is a sound device of yours.
    """

    boosts: tuple[Boost, ...] = ()
    """The boosts of the outputs and inputs that are there (`audio.boost`)."""
    nodes: tuple[OwnNode, ...] = ()
    """The nodes of the daemon's filters and hold sinks (see `OwnNode`), of this daemon and any other."""

    def boost_of(self, direction: Direction, device: str) -> Boost | None:
        """The boost of a device (by node name), None without one or while the device is not there."""
        return next((boost for boost in self.boosts if boost.direction == direction and boost.device == device), None)

    def filter_of(self, channel: str) -> Stream | None:
        """The output stream of the loudness filter of the channel, None while it is not there."""
        return next((stream for stream in self.filters if stream.loudness == channel), None)

    def stream(self, index: int) -> Stream | None:
        """A stream by its index: of an application, or of a loudness filter."""
        return next((stream for stream in (*self.streams, *self.filters) if stream.index == index), None)

    def devices(self, direction: Direction) -> tuple[Device, ...]:
        return self.outputs if direction == Direction.OUTPUT else self.inputs

    def default_name(self, direction: Direction) -> str | None:
        return self.default_output if direction == Direction.OUTPUT else self.default_input

    def device(self, direction: Direction, name: str | None) -> Device | None:
        """A device by its node name or description, or the default device for None."""
        if name is None:
            name = self.default_name(direction)
            if name is None:
                return None
        return next((device for device in self.devices(direction) if device.matches(name)), None)

    def devices_matching(self, direction: Direction, names: tuple[str, ...]) -> tuple[Device, ...]:
        """The devices of `names` that are there, in their order (see `Device.matches`)."""
        found: dict[str, Device] = {}
        for name in names:
            found.update((device.name, device) for device in self.devices(direction) if device.matches(name))
        return tuple(found.values())

    def card(self, name: str | None) -> Card | None:
        return next((card for card in self.cards if card.name == name), None)

    def card_matching(self, pattern: str) -> Card | None:
        """The first card of the name or description (see `Card.matches`)."""
        return next((card for card in self.cards if card.matches(pattern)), None)

    def is_default(self, device: Device) -> bool:
        return self.default_name(device.direction) == device.name

    def streams_matching(self, patterns: tuple[str, ...], taken: tuple[str, ...] = ()) -> tuple[Stream, ...]:
        """The streams of the applications `patterns` take, except those `taken` takes (an earlier channel's)."""
        return tuple(
            stream for stream in self.streams if stream.matches(patterns) and not (taken and stream.matches(taken))
        )

    def streams_of_app(self, app: str) -> tuple[Stream, ...]:
        return tuple(stream for stream in self.streams if stream.app == app)

    def is_recorded(self, device: Device) -> bool:
        """Whether an application records the device (an input, or the monitor of an output) right now."""
        return any(
            capture.recording and capture.device == device.name and capture.direction == device.direction
            for capture in self.captures
        )

    def records_matching(self, patterns: tuple[str, ...], taken: tuple[str, ...] = ()) -> bool:
        """Whether one of the applications matching `patterns` (except those of `taken`) records something now."""
        return any(
            capture.recording and capture.matches(patterns) and not (taken and capture.matches(taken))
            for capture in self.captures
        )

    def records_app(self, app: str) -> bool:
        return any(capture.recording and capture.app == app for capture in self.captures)


DISCONNECTED = AudioState(connected=False)
