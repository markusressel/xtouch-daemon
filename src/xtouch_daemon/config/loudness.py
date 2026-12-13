"""
`[loudness]`: how the even loudness of `apps` channels (`loudness`) evens out, for each of its profiles. The daemon
turns these values into the controls of the Autogain of LSP Plugins and of the compressor after it (`audio.loudness`).
"""

from typing import Annotated, Literal

from pydantic import Field

from xtouch_daemon.config.base import Model

Profile = Literal["music", "movies", "speech", "night"]
"""How a filter evens out the loudness, for what the channel plays."""

Level = Annotated[
    float,
    Field(
        ge=-40.0,
        le=0.0,
        description="The loudness, in LUFS, the filter aims at. What comes out is a few LUFS lower, by `peak_cap`. "
        "Higher is louder.",
    ),
]
MaxLift = Annotated[
    float,
    Field(
        ge=0.0,
        le=36.0,
        description="Decibels a quiet part comes up by at most. 0 only turns loud parts down.",
    ),
]
PeakCap = Annotated[
    float,
    Field(
        ge=1.0,
        le=24.0,
        description="Decibels a sudden loud part may stand over `level` before the filter turns it down at once. "
        "Smaller evens out more.",
    ),
]
Rise = Annotated[
    float,
    Field(
        ge=0.1,
        le=100.0,
        description="Decibels a second the volume comes up by while it plays quieter than `level`. Slower is less "
        "audible.",
    ),
]
Fall = Annotated[
    float,
    Field(
        ge=0.1,
        le=100.0,
        description="Decibels a second the volume goes down by while it plays louder than `level`.",
    ),
]
Silence = Annotated[
    float,
    Field(
        ge=-84.0,
        le=-36.0,
        description="The loudness, in LUFS, below which the volume stays as it is: a pause, the noise of a room.",
    ),
]


CompressAbove = Annotated[
    float,
    Field(
        ge=-24.0,
        le=12.0,
        description="Decibels over `level` from which a scream or a bang is turned down. Below 0 is under `level`, "
        "where dialog often plays. Smaller turns down more.",
    ),
]
CompressRatio = Annotated[
    float,
    Field(
        ge=1.0,
        le=20.0,
        description="How hard a scream or a bang over `compress_above` is turned down: 8 turns 8 dB over it into "
        "1 dB. 1 turns nothing down.",
    ),
]


class LoudnessProfileConfig(Model):
    """How a profile of the even loudness evens it out."""

    level: Level
    max_lift: MaxLift
    peak_cap: PeakCap
    rise: Rise
    fall: Fall
    silence: Silence


# Each profile has its own defaults, so each is a model of its own. The defaults of `level` are measured: a video of
# YouTube (about -14 LUFS) comes out as loud as it goes in (ffmpeg's `ebur128`), so switching changes no volume. Those
# of `night` come from scripts/loudness_lab.py on a film of 30 minutes with screams (docs/development/loudness-lab.md):
# its compressor brings the loudest 3 % from 10 LU over the dialog (`movies`) to 7, at the same dialog; `silence` at
# -45 keeps the rumble of a quiet scene (-47 LUFS) where `movies` leaves it.


class MusicConfig(LoudnessProfileConfig):
    """Each track as loud as the next one. Within a track, quiet and loud parts stay as they are."""

    level: Level = -10.0
    max_lift: MaxLift = 4.0
    peak_cap: PeakCap = 6.0
    rise: Rise = 0.5
    fall: Fall = 1.0
    silence: Silence = -45.0


class MoviesConfig(LoudnessProfileConfig):
    """Quiet dialog comes up, explosions go down, as on a TV at night."""

    level: Level = -10.0
    max_lift: MaxLift = 9.0
    peak_cap: PeakCap = 5.0
    rise: Rise = 0.5
    fall: Fall = 2.0
    silence: Silence = -50.0


class SpeechConfig(LoudnessProfileConfig):
    """Each voice in a voice chat as loud as the others. Quiet ones come up more, and quicker."""

    level: Level = -13.0
    max_lift: MaxLift = 15.0
    peak_cap: PeakCap = 6.0
    rise: Rise = 6.0
    fall: Fall = 12.0
    silence: Silence = -45.0


class NightConfig(LoudnessProfileConfig):
    """As `movies`, and a short scream or bang is turned down at once, as in the night mode of a TV."""

    level: Level = -10.0
    max_lift: MaxLift = 9.0
    peak_cap: PeakCap = 5.0
    rise: Rise = 0.5
    fall: Fall = 2.0
    silence: Silence = -45.0
    compress_above: CompressAbove = -9.0
    compress_ratio: CompressRatio = 8.0


class LoudnessConfig(Model):
    """How the even loudness of channels (`loudness`) evens out, by profile."""

    music: MusicConfig = MusicConfig()
    movies: MoviesConfig = MoviesConfig()
    speech: SpeechConfig = SpeechConfig()
    night: NightConfig = NightConfig()

    def of(self, profile: Profile) -> LoudnessProfileConfig:
        return getattr(self, profile)
