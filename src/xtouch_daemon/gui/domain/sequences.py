"""
The startup and shutdown sequences as the GUI previews them: what each of the 8 strips shows a time into a sequence
(`states_at`), worked out with the steps and the wave of the daemon (`hardware.surface`), on strips of an example
(`EXAMPLE`). The preview loops: the sequence, then a pause on how it ends (`HOLD`).
"""

import math
from dataclasses import replace

from xtouch_daemon.config.values import Pace
from xtouch_daemon.hardware.protocol import Button
from xtouch_daemon.hardware.strip import FADER_TICK
from xtouch_daemon.hardware.surface import SHOW_STEPS, steps, wave_fader, wave_light
from xtouch_daemon.live.messages import StripState

GLIDE = 0.25
"""Seconds a fader takes to its value (or to the bottom) when its strip lights up (or goes dark), as the motors do."""
HOLD = 1.5
"""Seconds the preview stays on how a sequence ends before it plays it again."""
LEDS = tuple(button.name.lower() for button in Button)
"""The buttons as `StripState.leds` names them, top to bottom."""


def _strip(color: str, name: str, value: str, fader: float, meter: int, ring: int, lit: str = "") -> StripState:
    return StripState(
        color=color,
        text=(name, value),
        leds={led: "on" if led == lit else "off" for led in LEDS},
        ring=ring,
        ring_mode="dot",
        fader=fader,
        touched=False,
        meter=meter,
    )


EXAMPLE = (
    _strip("cyan", "Phones", "46%", 0.46, 9, 4),
    _strip("green", "Buds", "44%", 0.44, 0, 6),
    _strip("blue", "Browser", "60%", 0.6, 6, 6, "select"),
    _strip("off", "", "", 0.0, 0, 0),
    _strip("yellow", "VoIP", "idle", 0.0, 0, 6),
    _strip("white", "Spotify", "72%", 0.72, 10, 6),
    _strip("magenta", "Mic", "80%", 0.8, 8, 6, "rec"),
    _strip("yellow", "Light", "65%", 0.65, 0, 11),
)
"""What the 8 strips show while the daemon runs: the strips of the example."""

DARK = StripState(
    color="off",
    text=("", ""),
    leds=dict.fromkeys(LEDS, "off"),
    ring=0,
    ring_mode="dot",
    fader=0.0,
    touched=False,
    meter=0,
)
"""A strip before the startup sequence and after the shutdown sequence: dark, its fader at the bottom."""


def _wave_time(pace: Pace) -> float:
    """Seconds the wave of `show` takes on one strip, in whole ticks of the fader as the daemon goes."""
    return 2 * SHOW_STEPS * max(1, round(pace.step / FADER_TICK)) * FADER_TICK


def _starts(pace: Pace, startup: bool) -> dict[int, float]:
    """When the turn of each strip comes, in seconds from the start."""
    return {index: number * pace.delay for number, step in enumerate(steps(pace.sequence, startup)) for index in step}


def duration(pace: Pace, startup: bool) -> float:
    """Seconds from the start of a sequence until the last strip is done."""
    last = max(_starts(pace, startup).values())
    return last + (_wave_time(pace) if pace.sequence == "show" else GLIDE)


def _ease(fraction: float) -> float:
    """0..1 to 0..1, slow at both ends: how a fader glides."""
    return (1 - math.cos(math.pi * fraction)) / 2


def _glide(before: StripState, after: StripState, since: float) -> StripState:
    """`after`, with its fader on the way from where `before` had it, `since` seconds after the change."""
    start, end = before.fader or 0.0, after.fader or 0.0
    done = min(1.0, max(0.0, since / GLIDE))
    return replace(after, fader=start + (end - start) * _ease(done))


def _in_wave(strip: StripState, pace: Pace, startup: bool, since: float) -> StripState:
    """A strip `since` seconds into its wave: its LCD white, its light going up and down, its fader up and down."""
    wave = _wave_time(pace)
    step = min(2 * SHOW_STEPS - 1, int(since / wave * 2 * SHOW_STEPS))
    ring, center, meter, buttons = wave_light(step)
    start = 0.0 if startup else strip.fader or 0.0
    end = (strip.fader or 0.0) if startup else 0.0
    peak = max(pace.fader, start, end)
    return replace(
        strip,
        color="white",
        # at startup the strip tells what it is only after the wave
        text=("", "") if startup else strip.text,
        leds={led: "on" if on else "off" for led, on in zip(LEDS, buttons, strict=True)},
        ring=ring,
        ring_mode="wrap",
        ring_center=center,
        meter=meter,
        fader=wave_fader(min(1.0, since / wave), start, peak, end),
    )


def states_at(pace: Pace, startup: bool, time: float, strips: tuple[StripState, ...] = EXAMPLE) -> list[StripState]:
    """What each strip shows `time` seconds into the startup sequence (`startup`) or the shutdown sequence."""
    before, after = (DARK, None) if startup else (None, DARK)
    states: list[StripState] = []
    for index, start in sorted(_starts(pace, startup).items()):
        strip = strips[index]
        first, last = before or strip, after or strip
        since = time - start
        if since < 0:
            states.append(first)
        elif pace.sequence == "show" and since < _wave_time(pace):
            states.append(_in_wave(strip, pace, startup, since))
        else:
            ended = since - (_wave_time(pace) if pace.sequence == "show" else 0.0)
            # after the wave the fader is where the wave left it: already at its end
            states.append(last if pace.sequence == "show" else _glide(first, last, ended))
    return states
