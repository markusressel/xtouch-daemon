"""
The kinds of values of options (labels, volumes, colors, ...), and what the values of choices mean.
"""

import shlex
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import AfterValidator, BeforeValidator, Field

from xtouch_daemon.config.base import Meanings
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Color

ColorName = Literal["off", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]

COLORS = Meanings({"off": "No backlight."})
"""The colors name themselves; only `off` needs a word."""
LitColorName = Literal["red", "green", "yellow", "blue", "magenta", "cyan", "white"]
"""A color with the backlight on: for text that must be read, e.g. the banner of a mode."""


Indicator = Literal["off", "recording", "playing", "default", "muted"]
"""What a button LED shows, see `INDICATORS`."""

INDICATORS = Meanings(
    {
        "off": "The LED stays dark.",
        "recording": "Lit while an application records from the device, e.g. a screen recorder from an output. On "
        "`apps` and `auto` strips: while the application records anything. Level meters don't count.",
        "playing": "Lit while audio flows: the device runs, or a stream of the applications plays.",
        "default": "Lit while the device is the default output or input. Never on `apps` and `auto` strips.",
        "muted": "Lit while the strip is muted, like the Mute LED.",
    }
)


EncoderMode = Literal["volume", "balance", "pick", "media", "homeassistant"]
"""What the encoder of a strip does, see `ENCODER_MODES`."""

ENCODER_MODES = Meanings(
    {
        "volume": "Turn: the volume in fine steps (`behavior.encoder_step`), the fader follows. Push: "
        "`behavior.reset_volume`.",
        "balance": "Turn: the balance between left and right, 5 % per step. Push: centers it. Nothing on mono "
        "devices and streams.",
        "pick": "Turn: picks another application that has no strip of its own. Push: pins it, so it stays after it "
        "stopped playing.",
        "media": "Turn: seeks in the track of the media player, 5 s per step. Push: plays or pauses.",
        "homeassistant": "Turn: changes a number entity in Home Assistant (0..100), e.g. for the brightness of a "
        "light. Push: an event there. Needs `[mqtt]`.",
    }
)

MeterPoint = Literal["pre_fader", "post_fader"]
"""Where the meter of a strip takes the level, see `METER_POINTS`."""

MeterSmoothing = Literal["dips", "fall", "off"]
"""How a meter keeps from flickering, see `METER_SMOOTHINGS`."""
METER_SMOOTHINGS = Meanings(
    {
        "dips": (
            "The meter rises and falls at once. Only a dip by one LED waits, by `meter_dip_hold`, so the meter "
            "doesn't flicker."
        ),
        "fall": "The meter rises at once and falls slowly, by `meter_fall`, like the meters of most audio programs.",
        "off": "The meter shows each level as it comes, 40 times a second. It reacts fastest, and flickers with music.",
    }
)

MuteLed = Literal["on", "flash"]
"""How the LED of Mute shows that the strip is muted, see `MUTE_LEDS`."""

LcdAlign = Literal["left", "center"]
"""Where a line of the LCD of a strip puts its text, see `LCD_ALIGNS`."""
LCD_ALIGNS = Meanings(
    {
        "left": "At the left edge.",
        "center": "In the middle.",
    }
)

SleepWake = Literal["strip", "all", "none"]
"""What a hand on the sleeping control surface wakes, see `SLEEP_WAKES`."""
SLEEP_WAKES = Meanings(
    {
        "strip": "The strip you touch lights up for a moment, then sleeps again.",
        "all": "All strips wake up, and sleep ends.",
        "none": "Nothing lights up. The controls work in the dark.",
    }
)
SleepPeek = Annotated[float, Field(ge=1, le=60)]
"""Seconds a strip that a hand woke stays lit after the last touch."""

MUTE_LEDS = Meanings(
    {
        "on": "Lit while muted.",
        "flash": "Flashes while muted: harder to miss, e.g. for a microphone.",
    }
)

HideStreams = Literal["filters", "virtual", "none"]
"""Which streams are no applications, see `HIDE_STREAMS`."""
HIDE_STREAMS = Meanings(
    {
        "filters": "The output of filter chains, e.g. an equalizer or a boost.",
        "virtual": "Also loopbacks, echo cancellation and other virtual devices.",
        "none": "Every stream is an application, except the daemon's own loudness filters.",
    }
)

METER_POINTS = Meanings(
    {
        "pre_fader": "The level before the volume, like on a hardware mixer: the meter stays up while the fader is "
        "down. A muted output still shows its level; applications and inputs go dark while muted or at 0.",
        "post_fader": "The level after the volume and Mute: what you hear, or what applications get from the input. "
        "Dark while muted.",
    }
)

FaderMode = Literal["volume", "homeassistant"]

FADER_MODES = Meanings(
    {
        "volume": "The fader sets the volume.",
        "homeassistant": "The fader sets a number entity in Home Assistant (0..100), e.g. for the brightness of a "
        "light; the encoder sets the volume. Needs `[mqtt]`.",
    }
)

ENCODERS: dict[str, tuple[EncoderMode, ...]] = {
    "output": ("balance", "volume", "homeassistant"),
    "input": ("balance", "volume", "homeassistant"),
    "apps": ("media", "volume", "balance", "homeassistant"),
    "auto": ("pick", "media", "volume", "balance", "homeassistant"),
}
"""The encoders of each strip type, its default first."""


def default_encoder(strip_type: str, fader: object = "volume") -> EncoderMode:
    """
    What the encoder of a strip of the type does without `encoder`: the volume if the fader does not set it (it is
    bound to Home Assistant or to a program).
    """
    return "volume" if fader != "volume" else ENCODERS[strip_type][0]


def color_of(name: ColorName) -> Color:
    return Color.BLACK if name == "off" else Color[name.upper()]


Label = Annotated[str, Field(max_length=protocol.LCD_CELL_WIDTH, pattern=r"^[\x20-\x7e]*$")]
LongLabel = Annotated[str, Field(min_length=1, max_length=60)]
"""A name outside the LCD (`long_label`): any characters, e.g. "Speakers" or "Kopfhörer"."""
"""What fits on the LCD: 7 characters of ASCII."""


VOLUME_LIMIT = 200
"""The loudest volume a fader may reach, in percent: above 100 % the audio is amplified in software."""

Volume = Annotated[int, Field(ge=0, le=VOLUME_LIMIT)]
"""A volume in percent."""
Boost = Annotated[float, Field(ge=0, le=20)]
"""Decibels a boost makes an output or input louder (`audio.boost`), 0 for none."""


FaderNumber = Annotated[int, Field(ge=1, le=protocol.STRIPS)]
"""A fader of the device, 1 on the left."""

Sequence = Literal["instant", "sweep", "curtain", "show"]
"""How the strips light up after a connect and go dark at the end, see `surface.steps()`."""

STARTUP_SEQUENCES = Meanings(
    {
        "instant": "All strips light up at once.",
        "sweep": "One strip after the other from the left.",
        "curtain": "From the middle outwards, pair by pair (4 and 5 first, 1 and 8 last).",
        "show": "A wave runs across from the left: each strip turns white, its ring, meter and buttons light up and "
        "go off again, its fader rises and falls. Behind it the strips show what they are.",
    }
)

SHUTDOWN_SEQUENCES = Meanings(
    {
        "instant": "All strips go dark at once.",
        "sweep": "One strip after the other from the right.",
        "curtain": "From the outside in, pair by pair.",
        "show": "The wave of the startup, from the right; behind it the strips are dark and their faders down.",
    }
)


SequenceDelay = Annotated[int, Field(ge=0, le=1000)]
"""Milliseconds between the steps of a startup or shutdown sequence."""
ShowStep = Annotated[int, Field(ge=10, le=200)]
"""Milliseconds per step of the light of a strip in the sequence `show`."""
Percent = Annotated[int, Field(ge=0, le=100)]
"""A share in percent."""


@dataclass(frozen=True)
class Pace:
    """A startup or shutdown sequence and how fast it goes (see `DeviceConfig.pace()`)."""

    sequence: Sequence = "sweep"
    delay: float = 0.08
    """Seconds between its steps: from one strip (`sweep`, `show`) or pair (`curtain`) to the next."""
    step: float = 0.03
    """For `show`: seconds per step of the light of a strip."""
    fader: float = 0.6
    """For `show`: how high (0..1) the faders rise."""


INSTANT = Pace("instant", 0, 0, 0)
"""A sequence without options of its own."""


@dataclass(frozen=True)
class FaderMotion:
    """How fast the motor faders glide (see `FadersConfig`): the smooth times of the springs, in seconds."""

    glide: float
    """Of a move to a new value."""
    slow_glide: float
    """Of a big move: a fader put away, the first move after a connect."""
    ease_in: float = 0.05
    """Seconds a fader takes to come up to speed when it starts or turns around (0: at once)."""
    bottom_clearance: float = 0.02
    """The part of the travel at the bottom (0..1) the faders keep clear of: the volume 0 sits above it."""
    top_clearance: float = 0.02
    """The part of the travel at the top (0..1) the faders keep clear of: the top of the scale sits below it."""


GlideTime = Annotated[int, Field(ge=20, le=2000)]
"""Milliseconds a fader takes to glide to its target, about."""
EaseTime = Annotated[int, Field(ge=0, le=500)]
"""Milliseconds a fader takes to come up to speed."""
Clearance = Annotated[int, Field(ge=0, le=10)]
"""Percent of the travel of a fader."""


Slug = Annotated[str, Field(pattern=r"^[a-z0-9_]+$", max_length=64)]
"""Part of entity IDs and MQTT topics: lower case letters, digits and underscores."""


def _split_command(value: object) -> object:
    """A command as one string is split like a shell would (quotes), but nothing is expanded."""
    if not isinstance(value, str):
        return value
    try:
        return tuple(shlex.split(value))
    except ValueError as e:
        raise ValueError(f"can't split the command: {e}") from e


SPLIT_COMMAND = BeforeValidator(_split_command, json_schema_input_type=str | list[str])
"""How a `Command` takes one string; the GUI knows a command by it."""


def _a_command(value: tuple[str, ...]) -> tuple[str, ...]:
    if not value:
        raise ValueError("an empty command: name the program first")
    if any(not part.strip() for part in value):
        raise ValueError("an empty part of the command")
    return value


Command = Annotated[tuple[str, ...], SPLIT_COMMAND, AfterValidator(_a_command)]
"""A program and its arguments, run without a shell (`launch`)."""

LAUNCH_HELP = (
    "A program that Select starts while none of the applications runs, with its arguments. It runs without a shell, "
    "so nothing is expanded. E.g. `mumble mumble://me@voice.example.org/Gaming`."
)
"""The help of `launch`, which several strip types have."""
LAUNCH_WHEN_RUNNING_HELP = (
    "Select starts `launch` also while the application runs, e.g. a `mumble://` URL that connects a running Mumble "
    "to a server."
)
