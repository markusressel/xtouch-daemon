"""
What goes over the socket of the live view: snapshots of the device, the requests of the GUI and their replies.
"""

import dataclasses
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import SecretStr

from xtouch_daemon.config.model import Config
from xtouch_daemon.config.values import HideStreams, MeterSmoothing
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import StripEvent
from xtouch_daemon.hardware.strip import glided, smooth_time
from xtouch_daemon.simulator.device import METER_FALL
from xtouch_daemon.slots.outcomes import Situation

VERSION = 2
"""Changes when a line means something else; a client ignores lines of another version."""


STREAM_VERSION = 3
"""The version of the stream (`StartStream`): the lines of a stream carry it, a client from before skips them."""


FEATURES = (
    "preview",
    "mode",
    "override",
    "play",
    "situation",
    "on_device",
    "test",
    "log",
    "act",
    "mix",
    "custom",
    "stream",
    "reload",
    "sleep",
    "kept",
)
"""The requests this daemon takes. An older daemon tells none, so the GUI knows that it can't preview."""


@dataclass(frozen=True)
class Glide:
    """A fader on its way to `target`: the GUI draws the rest of the way, as the daemon moves it (`hardware.strip`)."""

    at: float
    """When the fader was at the position of the state (`time.monotonic()`, the same in the GUI on this machine)."""
    velocity: float
    """Its speed then, in ranges (0..1) per second."""
    target: float
    """Where it goes, 0..1."""
    slow: bool = False
    """Whether it moves slowly (see `FADER_SLOW_SMOOTH_TIME`): from a daemon before `smooth`."""
    smooth: float | None = None
    """The smooth time of its glide, in seconds (`[faders]`); None from a daemon before 0.6.0."""
    ease: float = 0.0
    """Seconds it takes to come up to speed (`[faders] ease_in`); 0 from a daemon without it."""
    ramp: float = 1.0
    """How far it came up to speed then, 0..1."""


@dataclass(frozen=True)
class StripState:
    """
    What one strip shows. What moves by itself is told once, with its time, and the GUI draws it moving: a meter falls
    from its level (`meter_now()`), a fader glides to its target (`fader_now()`). The daemon sends a state only when it
    changed otherwise.
    """

    color: str
    """The backlight of the LCD, a color name of the configuration ("off" for dark)."""
    text: tuple[str, str]
    """The two lines of the LCD."""
    leds: dict[str, str]
    """The LED of each button ("rec", "solo", "mute", "select"): "off", "on" or "flash"."""
    ring: int
    """The position of the LED ring, 0 (off) to `protocol.RING_MAX`."""
    ring_mode: str
    """How the ring shows the position, a `RingMode` in lower case: "dot", "boost_cut", "wrap" or "spread"."""
    fader: float | None
    """Where the fader is (0..1), None while that is not known."""
    touched: bool
    """Whether a finger is on the fader."""
    meter: int
    """The level of the meter, 0..`protocol.METER_MAX`, as it was set: it falls from there (see `meter_at`)."""
    meter_at: float | None = None
    """When the meter was set (`time.monotonic()`); None for a level that stays (a demo)."""
    glide: Glide | None = None
    """How the fader glides from `fader`, None while it stays."""
    ring_center: bool = False
    """Whether the center bit of the ring is set: the two LEDs at its ends light."""
    controls: dict[str, str] | None = None
    """
    What each control does now, in a line, for its tooltip: "encoder", "fader", "rec", "solo", "mute" or "select" to
    the text. Only the controls that do something; None while nobody tells (a daemon before 0.3.0).
    """
    name: str | None = None
    """The name of what the strip controls, as the texts of `controls` write it: the GUI colors it there."""


def meter_now(state: StripState, now: float) -> int:
    """The level the meter of `state` shows at `now`: it falls by a level every `METER_FALL`, as the device lets it."""
    if state.meter_at is None:
        return state.meter
    return max(0, state.meter - int(max(0.0, now - state.meter_at) / METER_FALL))


def fader_now(state: StripState, now: float) -> float | None:
    """Where the fader of `state` is at `now`: on its way to the target of its glide, as the daemon moves it."""
    glide = state.glide
    if glide is None or state.fader is None:
        return state.fader
    scale = protocol.FADER_MAX
    smooth = glide.smooth if glide.smooth is not None else smooth_time(glide.slow)
    position = glided(
        state.fader * scale,
        glide.velocity * scale,
        glide.target * scale,
        smooth,
        max(0.0, now - glide.at),
        glide.ease,
        glide.ramp,
    )
    return position / scale


def moving(state: StripState, now: float) -> bool:
    """Whether something of `state` still moves by itself at `now`: its meter falls, or its fader glides."""
    if state.meter_at is not None and meter_now(state, now) > 0:
        return True
    return state.glide is not None and fader_now(state, now) != state.glide.target


@dataclass(frozen=True)
class FailingPart:
    """A part of the daemon that failed (see `system.tasks`): it starts again after a delay, or it gave up."""

    name: str
    """E.g. "meters", "sound server"."""
    state: str
    """"backing off" (it starts again soon) or "failed" (the daemon ends)."""
    restarts: int
    """How often it started again since the daemon started."""
    error: str | None
    """Its last failure, e.g. "KeyError: 'x'"."""


@dataclass(frozen=True)
class MqttState:
    """The connection to the MQTT broker of Home Assistant."""

    broker: str
    """`host:port`."""
    username: str | None
    connected: bool
    ready: bool
    """Connected, and the states Home Assistant keeps for the entities are in."""
    error: str | None
    """Why the last attempt to connect failed or the connection ended (the broker's words), None while connected."""
    entities: int
    """The entities of the configuration in Home Assistant."""


@dataclass(frozen=True)
class VoipClient:
    """A voice chat client the provider follows, e.g. Mumble through its plugin."""

    client: str
    channel: str | None = None
    """The channel of the user in it, if it tells one."""


@dataclass(frozen=True)
class HomeAssistantState:
    """The connection to the API of Home Assistant (`[homeassistant]`), for the parts bound to its entities."""

    url: str
    """The address of Home Assistant, as configured."""
    connected: bool
    """Logged in with the token."""
    synced: bool
    """Connected, and the states of the entities are in."""
    error: str | None
    """Why the last attempt to connect failed or the connection ended, None while connected."""
    entities: int
    """The entities Home Assistant has (none while not connected)."""
    watched: int
    """The entities the parts show or set."""
    version: str | None = None
    """The version of Home Assistant, once connected."""


@dataclass(frozen=True)
class VoipState:
    """Where the participants of `voip` strips come from (`[voip]`)."""

    provider: str
    """`bridge` or `demo`."""
    connected: bool
    """Whether the provider knows the voice chat now; for `bridge`: a plugin is connected."""
    client: str | None
    """
    What the plugin calls its voice chat client, e.g. "mumble"; with several clients their names, e.g.
    "mumble, teamspeak".
    """
    channel: str | None
    """The channel of the user, if the plugin tells it; with several clients the first one."""
    participants: int
    names: tuple[str, ...] = ()
    """The names of the participants, in the order of the provider."""
    ids: tuple[str, ...] = ()
    """The ids of the participants (what the provider knows them by), as `names`; empty from an older daemon."""
    clients: tuple[VoipClient, ...] = ()
    """Each client with its channel, in the order they came; empty from an older daemon."""


@dataclass(frozen=True)
class HoldReason:
    """
    One thing that holds a channel, a member of a pool or the candidate of a slot now. `kind` is one of:
    `playing` (an application plays: `what` is the application), `paused` (a paused media player: its name),
    `window` (a window you can see: the process), `recording` (an application records: its name), `process` (a
    process runs: its name), `person` (a person in the voice chat: the name), `voice_chat` (in a channel of the voice
    chat), `device` (a sound device is there: its name), `state` (a state or mode the candidate asks for is on: its
    name), `hold` (it stopped, and stays a while: `what` is what stopped), `always` (it needs nothing: an output, an
    input, a custom channel; `what` is "").
    """

    kind: str
    what: str


@dataclass(frozen=True)
class Pending:
    """A timer that runs: the value changes to `towards` at `until` if nothing changes before. Unix times."""

    towards: bool
    since: float
    until: float


@dataclass(frozen=True)
class HoldView:
    """What holds a channel (`subject` is its name) or a member of a pool (`app:Telegram`, `person:Alice`)."""

    subject: str
    present: bool
    reasons: tuple[HoldReason, ...] = ()
    """What holds it now; empty while nothing does (it may still stay: `pending`)."""
    pending: Pending | None = None
    """The timer that runs for it: `present_after`, `absent_after`, the `hold` of a pool, `delay_on`/`delay_off`."""


@dataclass(frozen=True)
class SlotView:
    """What a slot shows (see `slots.resolver.Shown`) and why."""

    slot: int
    candidate: int | None
    """The index of the candidate in the slot's stack, None for nothing at all."""
    channel: str | None
    pool: str | None
    member: str | None
    """The application (`app:<name>`), person (`person:<name>`) or channel a pool hands out."""
    why: tuple[str, ...]
    hold: HoldView | None = None
    """
    What holds what the slot shows: the reasons of its channel or member and the states its candidate asks for;
    `pending` is the timer that ends it soonest (or brings it). None for nothing at all, or from an older daemon.
    """
    then: str | None = None
    """What the slot shows once that goes (a channel, or a member as `member`), None for nothing."""


@dataclass(frozen=True)
class StateView:
    """A state or mode."""

    name: str
    value: bool
    mode: bool
    """Whether it is a mode (picked with `SetMode`, not overridden)."""
    since: str | None
    """When it got its value, an ISO time; None before the first step."""
    source: str | None
    """What turned it on (`mumble runs`, `override`, ...), None while it is off."""
    override: str
    """`auto`, `on` or `off`."""
    history: tuple[tuple[float, bool], ...] = ()
    """
    When it got which value in the last day, oldest first, as Unix times: its changes, and the one before them (its
    value at the start of the day).
    """
    pending: Pending | None = None
    """The `delay_on` or `delay_off` that runs, None without one."""


@dataclass(frozen=True)
class KeptApp:
    """
    An application whose streams are gone and that the daemon still keeps, as `playing` for its slots and channels:
    the mixer keeps its row at least as long.
    """

    app: str
    """The name of the application, as the sound server says it."""
    paused: bool
    """Its paused media player keeps it (else it stopped and stays a while)."""
    until: float | None
    """When the daemon lets it go if nothing changes (a Unix time); None while its player or its channel keeps it."""


@dataclass(frozen=True)
class SlotsState:
    """The slots of a configuration of channels, states and slots."""

    mode: str
    """The mode that is on (`default` without another one)."""
    mode_pick: str | None
    """The mode picked by hand, None while the rules decide."""
    slots: tuple[SlotView, ...]
    states: tuple[StateView, ...]
    waiting: dict[str, tuple[str, ...]]
    """Per pool, the members that got no slot."""
    now: Situation | None = None
    """Reality as a situation, where Simulate starts (see `situation_now`); None before the first step."""
    holds: tuple[HoldView, ...] = ()
    """What holds each channel and each member of a pool, in the order of the file (channels, then members)."""
    kept: tuple[KeptApp, ...] = ()
    """The applications without a stream that the daemon still keeps (feature `kept`)."""


@dataclass(frozen=True)
class ButtonView:
    """A button of a custom channel that does something when pressed: what `Act` "press" can do to it."""

    name: str
    """The button: `select`, `rec`, `solo` or `mute`."""
    tip: str
    """What a press does, in a sentence, e.g. "Runs a program of your own."."""
    led: str = "off"
    """Its LED as the strip shows it: "off", "on" or "flash"."""
    label: str = ""
    """The name of what it does (`label` of the button in the configuration); empty for none."""


@dataclass(frozen=True)
class ChannelView:
    """A channel of the configuration, whether a strip shows it or not: what `Act` can do to it."""

    id: str
    """The id of the channel (`[channel.<id>]`)."""
    choices: tuple[str, ...] = ()
    """The names of its `choices` (their labels, else devices, made unique); empty for a channel without."""
    available: tuple[str, ...] = ()
    """The choices that are there now (their device, or their card with its profile)."""
    choice: str | None = None
    """The choice it shows, or switches to; None while none is there, or without choices."""
    choosing: bool = False
    """Whether a switch to `choice` is on its way (its card switches profile, or it becomes the default)."""
    kind: str = ""
    """The type of the channel in the configuration (`output`, `apps`, `homeassistant`, ...); empty if not known."""
    label: str = ""
    """What the top line of its strip names it; empty for none."""
    color: str = ""
    """The color of its LCD (`ColorName`, e.g. `cyan`), also while it is idle; empty for none."""
    volume: int | None = None
    """The volume, in percent, it shows (a set one before the sound server confirms it); None while idle or without."""
    muted: bool | None = None
    """Whether it is muted; None while idle or without a volume."""
    devices: tuple[str, ...] = ()
    """The node names of the output or input it controls now."""
    streams: tuple[int, ...] = ()
    """The indexes of the playback streams it controls now (not the stream out of its loudness filter)."""
    loudness: bool | None = None
    """Whether its even loudness is on; None for a channel without even loudness."""
    loudness_profile: str | None = None
    """The profile of its even loudness (`music`, `movies`, `speech`, `night`); None without even loudness."""
    name: str = ""
    """
    Its name as the configuration gives it: the `label` of the channel, else its id (the label of a channel with
    choices names the choice). Empty from a daemon that doesn't tell it.
    """
    choice_devices: tuple[str, ...] = ()
    """The node name of the device of each of its `choices`, in their order; empty for one whose device isn't there."""
    choice_patterns: tuple[str, ...] = ()
    """The `device` of each of its `choices` in the configuration (a name, a description or a wildcard)."""
    value: float | None = None
    """
    The value of the fader of a custom channel (else of its encoder), in its own units between `value_min` and
    `value_max`; None while it is not known, or for a channel without one. `Act` "value" sets it.
    """
    value_min: float = 0.0
    value_max: float = 1.0
    value_text: str = ""
    """The value as its `format` writes it, e.g. `72%`; empty while it is not known."""
    level: float | None = None
    """The level of the `meter` of a custom channel, 0..1; None without one, or while it is not known."""
    buttons: tuple[ButtonView, ...] = ()
    """The buttons of a custom channel that do something when pressed (`Act` "press"), in the order of the strip."""
    max_volume: int = 150
    """
    The volume, in percent, of its fader at the top (its `max_volume`, else `behavior.max_volume`): where the bar of
    the mixer ends. 150 from a daemon that doesn't tell it, the end the mixer had before.
    """
    min_volume: int = 0
    """
    The volume, in percent, of its fader at the bottom (its `min_volume`, else 0): the mixer's bar takes no volume
    below it. 0 from a daemon that doesn't tell it.
    """
    boost: float | None = None
    """Decibels of the boost of the output or input it controls now (`[boost]`); None without one."""
    value_format: str = ""
    """
    The `format` of the value of a custom channel, e.g. `{value:.0%}`: the mixer writes a value it is dragged to as the
    LCD would. Empty for another channel, and from a daemon that doesn't tell it.
    """
    description: str = ""
    """
    The `description` of a custom channel: the mixer shows it under its name. Empty without one, for another channel,
    and from a daemon that doesn't tell it.
    """
    long_label: str = ""
    """
    Its name outside the LCD: the `long_label` that goes with `label` (of the choice or profile it shows, else of the
    channel), else `label`. Empty from a daemon that doesn't tell it.
    """
    channel_long_label: str = ""
    """The `long_label` of the channel itself, whatever it shows; empty without one."""
    choice_long_labels: tuple[str, ...] = ()
    """The `long_label` of each of its `choices`, in their order; empty for one without."""
    choice_ports: tuple[str, ...] = ()
    """
    The name of the port of each of its `choices` on its device: two choices can share a device. Empty for one without a
    port or whose device isn't there; empty as a whole while none has a port.
    """


@dataclass(frozen=True)
class Snapshot:
    """The state of the daemon and of everything the device shows."""

    config: str
    """The `fingerprint()` of the configuration the daemon uses."""
    device: bool
    """Whether the device is connected. The strips show what it would show (and does once it is back)."""
    sound_server: bool
    mqtt: bool | None
    """Whether the MQTT broker is connected; None without an [mqtt] section."""
    strips: tuple[StripState, ...]
    mqtt_state: MqttState | None = None
    """More on the connection of `mqtt` (an older daemon does not tell it)."""
    daemon_version: str | None = None
    """The version of the daemon that runs (an older daemon does not tell it)."""
    preview: bool = False
    """
    Whether the daemon runs a configuration that a GUI previews (`StartPreview`) instead of its file; `config` is the
    fingerprint of that one then.
    """
    features: tuple[str, ...] = ()
    """The requests the daemon takes (`FEATURES`), none for an older daemon."""
    voip: VoipState | None = None
    """The voice chat, None without `[voip]` (or for an older daemon)."""
    slots: SlotsState | None = None
    """The slots, states and mode; None for an older daemon."""
    virtual: bool = False
    """Whether the device is the virtual one (`run --virtual-device`), which the GUI can host."""
    simulated: bool = False
    """Whether the device shows a situation of the preview (`StartPreview.situation`): `slots` are its slots then."""
    test: bool = False
    """Whether the device runs its test (`StartTest`): the strips show the test, not the slots."""
    device_plugged: bool = False
    """
    Whether the device of `[device] name` is plugged in while the daemon drives the virtual one (`virtual`): the GUI
    offers to switch to it.
    """
    homeassistant: HomeAssistantState | None = None
    """
    The connection to the API of Home Assistant; None while the daemon has none (no `[homeassistant]`, no entities in
    the configuration, or an older daemon).
    """
    sounding: tuple[str, ...] = ()
    """
    The ids of the channels with sound right now (see `slots.sounding`): the GUI animates them. Empty from an
    older daemon.
    """
    broken_touch: tuple[int, ...] = ()
    """
    The faders (from 1) that a hand moved several times without a touch: their touch sensor seems broken (see
    `hardware.touch_watch`), and the GUI offers to make them `touchless_faders`. Empty from an older daemon.
    """
    stuck_touch: tuple[int, ...] = ()
    """
    The faders (from 1) whose touch sensor reports a touch without a move for a while (see `Surface.stuck_touch`):
    the X-Touch Extender doesn't move their motor until it lets go. Empty from an older daemon.
    """
    daemon_code: str | None = None
    """
    The code the daemon runs (`system.code`): its version, in a git checkout with a hash of its source. None until
    the daemon knows it (a moment after it starts), or from an older daemon.
    """
    file_taken: str | None = None
    """
    The `text_hash()` of the configuration file the daemon took last, None for none (or an older daemon). The GUI
    tells by it that the daemon runs a file the GUI finds problems in: the GUI runs older code then.
    """
    config_file: str | None = None
    """The path of the configuration file the daemon loads; None from an older daemon."""
    file_rejected: str | None = None
    """
    The `text_hash()` of the configuration file the daemon loaded last and did not take (it had errors, or could not
    run), None while it runs the file it loaded last (or from an older daemon). `file_error` says why.
    """
    file_error: str | None = None
    """Why the daemon did not take the file of `file_rejected`: the errors as `check-config` tells them."""
    channels: tuple[ChannelView, ...] = ()
    """The channels of the configuration, in the order of the file; empty from an older daemon."""
    hide_streams: HideStreams = "filters"
    """The streams that are no applications (`behavior.hide_streams`): the mixer hides them too."""
    meter_smoothing: tuple[MeterSmoothing, float, float] = ("dips", 20.0, 0.05)
    """
    How the meters keep from flickering (`behavior.meter_smoothing`, `meter_fall`, `meter_dip_hold` in seconds): the
    meters of the mixer do the same. The defaults from an older daemon.
    """
    last_good: bool = False
    """
    Whether the daemon runs the last configuration that loaded, because the file had errors when it started (see
    `daemon.last_good`).
    """
    failing: tuple[FailingPart, ...] = ()
    """The parts of the daemon that failed and don't run right now; empty while all run, or from an older daemon."""
    asleep: bool = False
    """Whether the control surface sleeps (`SetSleep`): its strips are dark, their faders where they are."""


@dataclass(frozen=True)
class TwinView:
    """
    What the virtual twin of a client shows (a `StartPreview` not `on_device`): its strips as its mirror of the device
    has them, and its slots, states and mode. Sent to the client of the twin only.
    """

    config: str
    """The `fingerprint()` of the configuration the twin runs."""
    strips: tuple[StripState, ...]
    slots: SlotsState


@dataclass(frozen=True)
class StartPreview:
    """
    Run this configuration (the whole TOML text, None: the file's), with a `situation` in that situation instead of
    the real one (see `docs/development/design/previews.md`), without writing the file. `on_device`: on the device,
    instead of the file. Otherwise on a virtual twin of this client: the daemon sends it a `TwinView` with every
    change, and without a `situation` the twin runs the situation of now. The daemon answers with a `Reply` of kind
    "preview"; sent again, the preview follows (also to the other place). It ends with `EndPreview`, with the
    connection and without a request for `daemon.PREVIEW_TIMEOUT` (see `KeepPreview`); on the device also when the
    file is loaded again or another client takes the device ("ended").
    """

    config: str | None
    situation: Situation | None = None
    on_device: bool = True


@dataclass(frozen=True)
class KeepPreview:
    """The heartbeat of a preview: the client is still there (a hung GUI keeps its connection open, but sends none)."""


@dataclass(frozen=True)
class EndPreview:
    """The preview of this client is not needed any more: the device runs the file again, the twin ends."""


@dataclass(frozen=True)
class SetMode:
    """With slots: pick a mode, or `auto` for the rules. The daemon answers with a `Reply` of kind "mode"."""

    mode: str


@dataclass(frozen=True)
class SetOverride:
    """
    With slots: the override of a state that is no mode, `auto`, `on` or `off`. The daemon answers with a `Reply` of
    kind "override".
    """

    state: str
    value: str


@dataclass(frozen=True)
class Reload:
    """
    Load the configuration file now, like SIGHUP. The daemon answers with a `Reply` of kind "reload": whether it runs
    the file (`message` has the errors if not), `data` the `file` and its `hash` (`text_hash()`). A file the daemon
    runs already is not loaded again (a preview of the GUI goes on).
    """


@dataclass(frozen=True)
class SetSleep:
    """
    Put the control surface to sleep (`on` True), wake it (False), or the other one of the two (None). The daemon
    answers with a `Reply` of kind "sleep": `message` is `on` or `off`, whatever it was before.
    """

    on: bool | None = None


@dataclass(frozen=True)
class Act:
    """
    An action of another program (`xtouch-daemon channel`): `action` on `target` (`channel:<id>`), with its `args`.
    The daemon does it as the button of the device does, and answers with a `Reply` of kind "act".
    """

    target: str
    action: str
    args: dict[str, Any] = dataclasses.field(default_factory=dict)


@dataclass(frozen=True)
class Play:
    """
    A hand on the device from the GUI (the mouse on the drawing in Play): the daemon takes `event` as if the device
    sent it, so the mixer acts, and the motor of a fader follows the moves. No answer.
    """

    event: StripEvent
    preview: bool = False
    """The hand is on the virtual twin of this client (its preview not `on_device`), not on the device."""


@dataclass(frozen=True)
class ForgetDevice:
    """Forget a device the daemon remembers (see `KnownDevice`), e.g. headphones that are gone for good. No answer."""

    name: str
    direction: str


@dataclass(frozen=True)
class StartTest:
    """
    Run the test of the device (`hardware.selftest`): the sweep, then every strip answers its controls, on the device
    and on its drawing (`Play` is an input of the test then). The slots go on, but nothing of theirs reaches the device
    until the test ends: with `EndTest`, with the connection, without a request for `daemon.TEST_TIMEOUT` (see
    `KeepTest`), when the device goes away, or when a preview takes the device ("test_ended"). The daemon answers
    with a `Reply` of kind "test". Another client that starts it takes it over.
    """


@dataclass(frozen=True)
class KeepTest:
    """The heartbeat of the test: the client is still there."""


@dataclass(frozen=True)
class EndTest:
    """The test of this client is done: the device shows the slots again."""


@dataclass(frozen=True)
class WatchLog:
    """
    Send the log of the daemon: the records it keeps (`live.log.LOG_SIZE`) at once, in a `LogLines` with `backlog`,
    then every new one, until `EndLog` or the end of the connection. The `LiveServer` answers it, not the daemon.
    """


@dataclass(frozen=True)
class EndLog:
    """The log is not needed any more (its window was closed)."""


@dataclass(frozen=True)
class StartStream:
    """
    Send changes instead of whole snapshots (see `live.stream`): a `StreamSnapshot` at once, then a `StripChanged`,
    `MetersChanged` or `PartChanged` for each part that changed. Sent again, it starts over with a snapshot. The
    `LiveServer` answers it, for every client (it tells nothing a snapshot doesn't).
    """

    version: int = STREAM_VERSION
    """The newest version of the stream the client reads."""


type DaemonRequest = (
    StartPreview
    | KeepPreview
    | EndPreview
    | SetMode
    | SetOverride
    | Reload
    | SetSleep
    | Act
    | Play
    | ForgetDevice
    | StartTest
    | KeepTest
    | EndTest
)
"""The requests the daemon handles (`LiveServer`'s `on_request`)."""


type LogRequest = WatchLog | EndLog
"""The requests of the log, which the `LiveServer` handles itself."""


type Request = DaemonRequest | LogRequest | StartStream


PARTS: dict[str, tuple[str, ...]] = {
    "slots": ("slots", "simulated"),
    "channels": ("channels", "hide_streams", "meter_smoothing"),
    "sounding": ("sounding",),
    "voip": ("voip",),
    "daemon": (
        "config",
        "device",
        "sound_server",
        "mqtt",
        "mqtt_state",
        "daemon_version",
        "preview",
        "features",
        "virtual",
        "test",
        "device_plugged",
        "homeassistant",
        "broken_touch",
        "stuck_touch",
        "daemon_code",
        "file_taken",
        "config_file",
        "file_rejected",
        "file_error",
        "last_good",
        "failing",
        "asleep",
    ),
}
"""
The parts of a `Snapshot` besides its strips, by the fields they have: a stream sends a part whole when one of its
fields changed. A field a newer daemon adds goes into a part; one that no part has is sent with the snapshot only.
"""


@dataclass(frozen=True)
class StreamSnapshot:
    """The whole state, the first line of a stream and after every new `generation`."""

    generation: str
    """Changes with the configuration (a reload, a preview): the events of another generation don't apply."""
    seq: int
    """The number of the latest event; each event of the stream has a higher one (the queue skips replaced ones)."""
    snapshot: Snapshot


@dataclass(frozen=True)
class StripChanged:
    """What one strip shows (`index`, from 0) changed: its whole state."""

    generation: str
    seq: int
    index: int
    strip: StripState


@dataclass(frozen=True)
class MetersChanged:
    """The meters changed: the level of each strip and when it was set (see `StripState.meter`, `meter_at`)."""

    generation: str
    seq: int
    meters: tuple[tuple[int, float | None], ...]


@dataclass(frozen=True)
class PartChanged:
    """A part of the snapshot changed (see `PARTS`): the values of its fields, by name."""

    generation: str
    seq: int
    part: str
    fields: dict[str, Any]


type StreamEvent = StreamSnapshot | StripChanged | MetersChanged | PartChanged


@dataclass(frozen=True)
class KnownDevice:
    """
    A device the daemon saw (see `daemon.device_memory`): it suggests it for a configuration also while it is not
    there, e.g. Bluetooth headphones that are off, or the digital output while the card is in its analog profile.
    """

    name: str
    description: str
    direction: str
    """"output" or "input"."""
    card: str | None
    """The sound card it belongs to, None for others (Bluetooth has its own cards)."""
    profile: str | None
    """The profile the card was in when the device was there: the one that makes it."""
    seen: float
    """When it was there last, in seconds since the epoch."""
    volume: int | None = None
    """Its volume, in percent, when it went last (kept now and then while it stays); None before that."""
    muted: bool | None = None
    """Whether it was muted when it went last; None before that."""


@dataclass(frozen=True)
class KnownDevices:
    """Every device the daemon remembers, sent when a client connects and whenever they change."""

    devices: tuple[KnownDevice, ...]


@dataclass(frozen=True)
class LogEntry:
    """A record of the log of the daemon, as its terminal or the journal show it."""

    seq: int
    """Counts the records of a daemon from 1: a gap means records that went by while the client fell behind."""
    time: float
    """When it was logged, in seconds since the epoch."""
    level: str
    """`DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`."""
    logger: str
    """The name of the logger, e.g. `xtouch_daemon.daemon.lifecycle`."""
    message: str
    """The message, with the traceback of an exception (more lines then)."""


@dataclass(frozen=True)
class LogLines:
    """Records of the log, for the clients that watch it (`WatchLog`)."""

    entries: tuple[LogEntry, ...]
    backlog: bool = False
    """The records the daemon kept, the answer to `WatchLog`: the client starts over with them."""


type ReplyKind = Literal[
    "preview", "ended", "mode", "override", "reload", "sleep", "act", "test", "test_ended", "error"
]


@dataclass(frozen=True)
class Reply:
    """
    An answer of the daemon, or news for a client. "preview": whether a `StartPreview` runs now (`message` says why
    not, e.g. the errors of the configuration, as `check-config` tells them). "ended": the preview of this client
    ended, `message` says why. "mode" and "override": whether a `SetMode` (`message` is the mode then,
    or why not) or a `SetOverride` was carried out. "reload": whether the daemon runs the file after a `Reload`.
    "sleep": a `SetSleep` was carried out, `message` is `on` or `off`.
    "test": whether a `StartTest` runs now (`message` says why not). "test_ended": the test of this client ended,
    `message` says why. "act": whether an `Act` was carried out (`code` says why not, for programs, `data` what it
    did). "error": a request could not be read, or is not allowed.
    """

    kind: ReplyKind
    ok: bool
    message: str = ""
    code: str | None = None
    """Why not, for programs (an `Act`): `unknown_target`, `unknown_action`, `bad_args`, `unknown_choice`, ..."""
    data: dict[str, Any] | None = None
    """What an `Act` did, e.g. `{"channel": "main_output", "choice": "Speaker"}`."""


def text_hash(text: str) -> str:
    """A short hash of the text of a configuration file (see `Snapshot.file_taken`)."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def fingerprint(config: Config) -> str:
    """
    A short hash of everything in a configuration, so the GUI can tell whether the daemon uses the saved file (a
    reload keeps the old configuration when the new one can't be used).
    """

    def plain(value: Any) -> Any:
        return value.get_secret_value() if isinstance(value, SecretStr) else str(value)

    # a configuration not read from a file (`Config()`) has no slots
    slots = config._slots.data if config._slots is not None else None
    data = json.dumps([config.model_dump(), slots], default=plain, sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()[:16]
