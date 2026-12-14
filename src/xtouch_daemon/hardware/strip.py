"""
A strip of the device: what it shows (LCD, LEDs, ring, meter) and where its fader is, which glides to its target
like a damped spring. `VirtualStrip` is the strip of a channel, on a slot of the device or off it (see
`daemon/binder.py`).
"""

import asyncio
import logging
from typing import TYPE_CHECKING, Literal

from xtouch_daemon.config.values import FaderMotion
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Button, Color, Led, RingMode

if TYPE_CHECKING:
    from xtouch_daemon.hardware.surface import Surface

_LOGGER = logging.getLogger(__name__)

type Claimable = Literal["fader", "encoder", "select", "rec", "solo"]
"""
What the controls of a slot (`[controls]`) can take of a strip of the device: the fader, the encoder with its ring,
and the buttons with their LEDs; not Mute, which stays with what the strip shows.
"""
CLAIMABLE_BUTTONS: dict[Button, Claimable] = {Button.REC: "rec", Button.SOLO: "solo", Button.SELECT: "select"}
type Maskable = Claimable | Literal["meter", "color", "lcd"]
"""
What a claim of the controls of a slot can show of a strip of the device instead of what the slot shows: the fader,
the ring of the encoder, the LEDs of the buttons (by the names of the buttons), the meter, the color and the second
line of the LCD.
"""

FADER_TICK = 0.01
FADER_SMOOTH_TIME = 0.1
"""
Motor faders glide to a new position instead of jumping there: they follow their target like a critically damped
spring (no overshoot) that reaches it in about FADER_SMOOTH_TIME. The spring keeps its speed when the target moves on,
so updates that come in steps (a volume dragged elsewhere arrives in 1-2 % steps) become one even movement instead of
a start and stop per step.
"""
FADER_SLOW_SMOOTH_TIME = 0.3
"""
The smooth time of the big moves: a fader that is put away (see `Strip.park()`), e.g. when the daemon stops, and the
first move after a connect. The motors stop short of the bottom after a fast move, a slower one gets there; and the
startup and shutdown sequences look calmer.
"""


FADER_SNAP = 4
FADER_SNAP_SPEED = 2000
"""
The fader is put at its target once it is this close (fader steps, about 0.02 %) and this slow (steps per second).
Closer is quieter: a last jump of 48 steps made the motor click when it stopped in a fifth of the moves, 4 in few.
"""
FADER_EASE_IN = 0.05
"""
Seconds a fader takes to come up to speed when it starts from rest or turns around (`[faders] ease_in`): the step the
spring asks for grows from 0 to all of it (smoothstep), so the motor doesn't start with a kick.
"""
FADER_CONFIRM_DELAYS = (0.15, 0.4)
"""
Seconds after a fader arrived at which its target is sent again, in case its motor stopped short of it.
"""
TOUCHLESS_NEAR = 0.02
"""
The share of its travel within which a fader without a working touch sensor stays where the hand left it. No touch
lets go of its motor: a target sent then makes the motor push against a hand that still rests on the fader, until it
arrives (e.g. at the top, a little below the end stop). So the motor gets where the hand left it, once: without a
target the device moves the fader back to the one it got last.
"""
FADER_REST = 0.0
"""
Where a fader is assumed to be when that is not known (after a connect): at the bottom, where the daemon leaves the
faders when it stops and where the device starts with them. So a fader glides there from the start too.
"""


def smooth_damp(position: float, velocity: float, target: float, smooth_time: float, dt: float) -> tuple[float, float]:
    """
    One step of a critically damped spring towards the target: the new position and velocity. The approximation of
    the exponential from "Game Programming Gems 4" (chapter 1.10), as Unity's SmoothDamp uses it.
    """
    omega = 2.0 / smooth_time
    x = omega * dt
    decay = 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
    change = position - target
    temp = (velocity + omega * change) * dt
    velocity = (velocity - omega * temp) * decay
    position = target + (change + temp) * decay
    return position, velocity


GLIDE_TICKS_MAX = 1000
"""The most ticks `glided()` takes (10 s): a glide arrives long before, this only bounds a stale one."""


def smooth_time(slow: bool, motion: FaderMotion | None = None) -> float:
    """The smooth time of a glide: of `motion` (the configuration), else FADER_SMOOTH_TIME or FADER_SLOW_SMOOTH_TIME."""
    if motion is None:
        return FADER_SLOW_SMOOTH_TIME if slow else FADER_SMOOTH_TIME
    return motion.slow_glide if slow else motion.glide


def to_device(fraction: float, motion: FaderMotion | None = None) -> int:
    """
    The position of the motor for 0.0..1.0 of a fader: between the clearances of `motion` (`[faders]`), so a fader at
    0 doesn't rest against its bottom end stop, and one at 1 doesn't push against its top one.
    """
    bottom, top = _bottom(motion), _top(motion)
    return bottom + round(max(0.0, min(1.0, fraction)) * (top - bottom))


def from_device(value: int, motion: FaderMotion | None = None) -> float:
    """
    The fader, 0.0..1.0, at a position of the motor (see `to_device()`): 0 at the bottom clearance and below, 1 at the
    top clearance and above.
    """
    bottom, top = _bottom(motion), _top(motion)
    return max(0.0, min(1.0, (value - bottom) / (top - bottom)))


def _bottom(motion: FaderMotion | None) -> int:
    """The position of the motor at the bottom clearance."""
    return 0 if motion is None else round(motion.bottom_clearance * protocol.FADER_MAX)


def _top(motion: FaderMotion | None) -> int:
    """The position of the motor at the top clearance."""
    return (
        protocol.FADER_MAX if motion is None else protocol.FADER_MAX - round(motion.top_clearance * protocol.FADER_MAX)
    )


def ease_in(motion: FaderMotion | None = None) -> float:
    """The ease-in of a glide: of `motion` (the configuration), else FADER_EASE_IN."""
    return FADER_EASE_IN if motion is None else motion.ease_in


def glide_step(
    position: float, velocity: float, target: float, smooth: float, ease: float = 0.0, ramp: float = 1.0
) -> tuple[float, float, float, bool]:
    """
    One FADER_TICK of a fader that glides to `target` (fader steps, 0..FADER_MAX) with the smooth time `smooth`: the
    new position, velocity and ramp, and whether it arrived (then it is at `target`, at rest). `ramp` (0..1) is how
    far the fader came up to speed, over `ease` seconds (see FADER_EASE_IN); it starts again from rest and when the
    fader turns around.
    """
    spring, spring_velocity = smooth_damp(position, velocity, target, smooth, FADER_TICK)
    starts = velocity == 0.0 or (spring - position) * velocity < 0.0
    if ease > 0.0 and (starts or ramp < 1.0):
        ramp = min(1.0, (0.0 if starts else ramp) + FADER_TICK / ease)
        eased = position + (spring - position) * ramp * ramp * (3.0 - 2.0 * ramp)
        velocity = (eased - position) / FADER_TICK
        position = eased
    else:
        position, velocity, ramp = spring, spring_velocity, 1.0
    if abs(target - position) <= FADER_SNAP and abs(velocity) <= FADER_SNAP_SPEED:
        return float(target), 0.0, 0.0, True
    return position, velocity, ramp, False


def glided(
    position: float,
    velocity: float,
    target: float,
    smooth: float,
    seconds: float,
    ease: float = 0.0,
    ramp: float = 1.0,
) -> float:
    """Where a gliding fader is `seconds` later, in the ticks of the daemon (see `glide_step()`)."""
    ticks = int(seconds / FADER_TICK)
    if ticks > GLIDE_TICKS_MAX:
        return float(target)
    for _ in range(ticks):
        position, velocity, ramp, arrived = glide_step(position, velocity, target, smooth, ease, ramp)
        if arrived:
            break
    return position


class Strip:
    """What one strip shows. Everything is remembered and shown again after a reconnect."""

    def __init__(self, surface: Surface, index: int):
        self._surface = surface
        self.index = index
        self.touched = False
        self.shown = True
        """Whether the device shows the strip: not after a connect until its turn in the startup sequence."""
        self.dark = False
        """
        Asleep (see `hardware.sleep`): its LCD, LEDs, ring and meter are off on the device, but it keeps what they
        show, and its fader goes on following its value.
        """
        self.color = Color.BLACK
        self.text = ["", ""]
        self.leds: dict[Button, Led] = dict.fromkeys(Button, Led.OFF)
        """All of them, so a connect turns off what the device still shows from before (e.g. Select of an app strip)."""
        self.ring: tuple[int, RingMode] = (0, RingMode.DOT)
        self.ring_center = False
        """Whether the center bit of the ring is set: the two LEDs at its ends light."""
        self.fader: int | None = None
        """Where the fader should be: None until it is known, so the fader does not move to 0 and back on a connect."""
        self._position: float | None = None
        """Where the fader is: what was sent to the motor last, or where a finger put it."""
        self._velocity = 0.0
        self._ramp = 0.0
        """How far the fader came up to speed, 0..1 (see `glide_step()`)."""
        self._slow = False
        """Whether the fader moves slowly (see FADER_SLOW_SMOOTH_TIME) until it arrives."""
        self._anchor: tuple[float, float, float, float, float] | None = None
        """
        The tick of the glide that the live view was told last: its time (of the event loop, and of `Surface.now()`),
        and the position, velocity and ramp of the fader then. The GUI draws the glide on from there, tick by tick
        (see `live.messages.Glide`), and the ticks follow that clock (see `step()`). None while there is none.
        """
        self._ticks = 0
        """The ticks since `_anchor`."""
        self._told: tuple[int, float, float] | None = None
        """The course of the glide at `_anchor` (see `_course()`)."""
        self._confirm_at: list[float] = []
        """When to send the target again (see FADER_CONFIRM_DELAYS)."""
        self._left_at: int | None = None
        """Where a hand left a fader without a working touch sensor, while it stays there (see TOUCHLESS_NEAR)."""
        self.steered = False
        """A hand elsewhere holds the fader (the GUI's, see `follow()`): only its moves drive the motor."""
        self.held = False
        """Moved without a touch, waiting for one (see TOUCH_GRACE): the motor keeps still like for a touch."""
        self.overlay: tuple[str, str] | None = None
        """What the LCD shows instead of `text` for a moment (see `Surface.banner()`), None for nothing."""
        self._described: dict[str, str] = {}
        self._claimed: dict[str, str] = {}
        self.named = ""
        """The name of what the controls control, as the texts of `controls` write it (see `set_controls`)."""

    @property
    def controls(self) -> dict[str, str]:
        """
        What each control does now ("encoder", "fader", "rec", "solo", "mute", "select"), in a line, for the tooltip of
        the live view: what its controller says, and what the controls of its slot (`[controls]`) say of the parts
        they take. Only controls that do something.
        """
        return {**self._described, **self._claimed}

    def set_controls(self, controls: dict[str, str], name: str = "") -> None:
        """
        What the controller of the strip says its controls do, and `name`, the name of what they control in those
        texts (e.g. `Spotify` in "The volume of Spotify."), for the GUI to color it.
        """
        if controls != self._described or name != self.named:
            self._described = dict(controls)
            self.named = name
            self._surface.on_change()

    def set_claimed(self, controls: dict[str, str]) -> None:
        """What the controls of the slot say the parts they take do: they replace what the controller says."""
        if controls != self._claimed:
            self._claimed = dict(controls)
            self._surface.on_change()

    @property
    def shown_text(self) -> tuple[str, str]:
        """The two lines the LCD shows: the overlay while there is one, else the text."""
        return self.overlay if self.overlay is not None else (self.text[0], self.text[1])

    def set_overlay(self, lines: tuple[str, str] | None) -> None:
        """Shows the lines on the LCD instead of the text (None: the text again)."""
        before = self.shown_text
        self.overlay = (
            None if lines is None else (lines[0][: protocol.LCD_CELL_WIDTH], lines[1][: protocol.LCD_CELL_WIDTH])
        )
        for line, text in enumerate(self.shown_text):
            if text != before[line]:
                self._send(self._lcd(line, text))

    def reset(self, to_end: bool = False) -> None:
        """
        Dark and empty, the fader at the bottom (e.g. before another strip configuration takes over); with `to_end`
        down to its end stop (the daemon stops), not only to the bottom clearance.
        """
        self.set_color(Color.BLACK)
        self.set_text(0, "")
        self.set_text(1, "")
        for button in Button:
            self.set_led(button, Led.OFF)
        self.set_ring(0)
        self.set_controls({})
        self.park(to_end)

    def park(self, to_end: bool = False) -> None:
        """
        Puts the fader away: slowly to the bottom (see FADER_SLOW_SMOOTH_TIME), above the bottom clearance; with
        `to_end` down to its end stop, where the device starts with its faders after it was switched off and on.
        """
        if to_end:
            self._move(0, slow=True)
        else:
            self.set_fader(0.0, slow=True)

    def set_fader(self, fraction: float, slow: bool = False) -> None:
        """
        Moves the fader to 0.0..1.0, unless a finger is on it: then it moves there when it is let go. A `slow` move
        stays slow until the fader arrived, even when the target changes on the way. Nothing while the GUI holds it
        (`steered`): the value lags behind the hand there.
        """
        if self.steered:
            return
        value = to_device(fraction, self._surface.motion)
        if self._position is not None and (
            (fraction <= 0.0 and self._position < value) or (fraction >= 1.0 and self._position > value)
        ):
            # a hand left it beyond the clearance of its end: pulling it back there would fight the end stop now
            value = round(self._position)
        self._move(value, slow)

    def _move(self, value: int, slow: bool) -> None:
        """Moves the fader to a position of its motor (see `set_fader()`)."""
        if self._left_at is not None and not self.touched:
            if abs(value - self._left_at) <= TOUCHLESS_NEAR * protocol.FADER_MAX:
                value = self._left_at
            else:
                self._left_at = None
        if value != self.fader:
            _LOGGER.debug(f"Fader {self.index + 1}: to {value}{' (touched)' if self.touched else ''}")
        self.fader = value
        self._slow = self._slow or slow
        if not (self.touched or self.held):
            self._surface.glide(self)

    def _send(self, message: bytes) -> None:
        if self.shown and not self.dark:
            self._surface.send(message)

    def set_dark(self, dark: bool) -> None:
        """Goes to sleep (everything but the fader off on the device) or wakes up and shows everything again."""
        if dark == self.dark:
            return
        self.dark = dark
        if not self.shown:
            return
        for message in self._lights():
            self._surface.send(message)
        if dark:
            self._surface.send_meter(protocol.meter(self.index, 0))
        self._surface.send_colors()

    def reveal(self, at: int | None = None) -> None:
        """
        Its turn in the startup sequence: shows everything, and the fader glides to its place, from `at` where the
        motor is known to be (from FADER_REST otherwise, see `connected()`).
        """
        self.shown = True
        for message in self.connected():
            self._surface.send(message)
        if at is not None:
            self._position = float(at)
            self._anchor = None
        self._surface.send_colors()
        if self.fader is not None:
            self._surface.glide(self)

    def arrived(self, at: int) -> None:
        """
        The surface drove the motor to `at` itself (the wave of `show`): the fader glides on from there, and its target
        is sent again later, in case the motor stopped short of it (see FADER_CONFIRM_DELAYS).
        """
        self._position = float(at)
        self._velocity = 0.0
        self._slow = False
        self._anchor = None
        now = asyncio.get_running_loop().time()
        self._confirm_at = [now + delay for delay in FADER_CONFIRM_DELAYS]
        if self.fader is not None and not (self.touched or self.held):
            self._surface.glide(self)

    def set_led(self, button: Button, state: Led) -> None:
        if self.leds.get(button) == state:
            return
        self.leds[button] = state
        self._send(protocol.led(self.index, button, state))

    def set_text(self, line: int, text: str) -> None:
        text = text[: protocol.LCD_CELL_WIDTH]
        if self.text[line] == text:
            return
        self.text[line] = text
        if self.overlay is None:
            self._send(self._lcd(line, text))

    def send_text(self) -> None:
        """Sends what the LCD shows again, e.g. after the alignment of its lines changed."""
        for line, text in enumerate(self.shown_text):
            if text.strip():
                self._send(self._lcd(line, text))

    def _lcd(self, line: int, text: str) -> bytes:
        """The message that shows `text` on a line of the LCD, where `Surface.lcd_align` puts it."""
        if self._surface.lcd_align[line] == "center":
            text = protocol.centered(text)
        return protocol.lcd_text(self.index, line, text)

    def set_ring(self, position: int, mode: RingMode = RingMode.DOT, center: bool = False) -> None:
        if (self.ring, self.ring_center) == ((position, mode), center):
            return
        self.ring = (position, mode)
        self.ring_center = center
        self._send(protocol.ring(self.index, position, mode, center))

    def set_color(self, color: Color) -> None:
        if self.color == color:
            return
        self.color = color
        self._surface.send_colors()

    def set_meter(self, level: int) -> None:
        """
        Lights the meter up to 0..METER_MAX. Not shown again after a connect: the device lets it fall by itself, a
        level is held by sending it again.
        """
        if self.shown and not self.dark:
            self._surface.send_meter(protocol.meter(self.index, level))

    @property
    def position(self) -> int | None:
        """Where the fader is (see `fader` for where it should be), None while that is not known."""
        return None if self._position is None else round(self._position)

    # -- the motor ------------------------------------------------------------------------------------------------

    def touch(self, touched: bool) -> None:
        self.touched = touched
        if not touched and self.fader is not None:
            rest, top = to_device(0.0, self._surface.motion), to_device(1.0, self._surface.motion)
            if self._position is not None and (
                (self.fader <= rest and self._position < rest) or (self.fader >= top and self._position > top)
            ):
                # at 0 or at 1, a hand left it beyond the clearance of that end: it stays there (see `set_fader()`)
                self.fader = round(self._position)
            if self._touchless() and self._position is not None:
                if abs(self.fader - self._position) <= TOUCHLESS_NEAR * protocol.FADER_MAX:
                    # it stays where the hand left it: the motor gets that place once, else the device moves the fader
                    # back to the target it got last (see TOUCHLESS_NEAR)
                    self.fader = self._left_at = round(self._position)
                    self._confirm_at.clear()
                    self._send(protocol.fader(self.index, self.fader))
                    return
                self._left_at = None
            # back to the value the fader stands for (usually the one that was set last). Also when the hand left it
            # there: let go, the device moves the fader back to the value it got last, from before the touch
            now = asyncio.get_running_loop().time()
            self._confirm_at = [now, *(now + delay for delay in FADER_CONFIRM_DELAYS)]
            self._surface.glide(self)

    def _touchless(self) -> bool:
        """Whether the fader has no working touch sensor (`touchless_faders`): nothing lets go of its motor."""
        return self.index in self._surface.touchless

    @property
    def glide(self) -> tuple[float, float, int, float, float, float, float | None] | None:
        """
        How the fader glides: its position and velocity (fader steps, per second), its target, its smooth time and
        ease-in (seconds), how far it came up to speed (0..1), and when it was there (`Surface.now()`). That is the
        tick the live view was told last, the same for every tick after it; None for now, before the first tick of a
        new course. None while it doesn't glide (a finger holds it, it is at its target, or it is not known yet), and
        while the wave of `show` drives it.
        """
        if self.touched or self.held or self.fader is None or self._position is None or self._surface.in_wave(self):
            return None
        if self._position == self.fader and self._velocity == 0.0:
            return None
        course = self._course()
        if self._anchor is not None and course == self._told:
            _loop_at, at, position, velocity, ramp = self._anchor
            return position, velocity, *course, ramp, at
        return self._position, self._velocity, *course, self._ramp, None

    def follow(self, value: int) -> None:
        """A hand elsewhere moved the fader to a motor position (the GUI's, see `Surface.play()`): it glides there."""
        self._move(value, slow=False)

    def moved_by_hand(self, value: int) -> None:
        self._position = value
        self._velocity = 0.0
        self._slow = False
        self._anchor = None

    def step(self, now: float) -> bool:
        """
        Moves the fader closer to its target, by the ticks since the last one (see `_due()`), or sends the target
        again once it is there (see FADER_CONFIRM_DELAYS). False once there is nothing left to do. `now` is the time of
        the event loop.
        """
        if self.touched or self.held or self.fader is None:
            self._confirm_at.clear()
            self._anchor = None
            return False
        if self._position is None:
            # the first move after a connect: from where the fader probably is, slowly
            self._position = FADER_REST
            self._velocity = 0.0
            self._slow = self._position != self.fader
            if not self._slow:
                # assumed to be there already: the target all the same, in case it is not
                self._surface.send(protocol.fader(self.index, self.fader))
                self._confirm_at = [now + delay for delay in FADER_CONFIRM_DELAYS]
                return True
        if self._position == self.fader and self._velocity == 0.0:
            self._anchor = None
            if self._confirm_at and now >= self._confirm_at[0]:
                self._confirm_at.pop(0)
                # the same target again tells the live view nothing; after a touch it is where the fader goes back to
                self._surface.send(protocol.fader(self.index, self.fader), not self._mirrored(self.fader))
            return bool(self._confirm_at)
        known = self._surface.mirror.strips[self.index].known
        course = self._course()
        due = self._due(now, course)
        if due <= 0:
            # woke before the next tick
            return True
        arrived = False
        for _ in range(due):
            self._position, self._velocity, self._ramp, arrived = glide_step(
                self._position, self._velocity, self.fader, course[1], course[2], self._ramp
            )
            self._ticks += 1
            if arrived:
                break
        if arrived:
            self._slow = False
            # each target engages the motor again: of a fader without a touch sensor against a hand that grips it
            self._confirm_at = [] if self._touchless() else [now + delay for delay in FADER_CONFIRM_DELAYS]
        # a tick on the course the live view was told: the GUI draws it (see `live.messages.Glide`). The first tick
        # of a course (a start, a new target or speed, a move from elsewhere), and the arrival, it is told
        tell = arrived or not known or self._anchor is None or course != self._told
        if tell:
            self._told, self._ticks = course, 0
            self._anchor = None if arrived else (now, self._surface.now(), self._position, self._velocity, self._ramp)
        self._surface.send(protocol.fader(self.index, round(self._position)), tell)
        return True

    def _due(self, now: float, course: tuple[int, float, float]) -> int:
        """
        The ticks of the glide due at `now`: one for a new course; else as many FADER_TICKs as passed since the tick
        the live view was told, less those done. A late tick catches up, so the fader is where the GUI draws it.
        """
        if self._anchor is None or course != self._told:
            return 1
        ticks = int((now - self._anchor[0]) / FADER_TICK + 1e-6)
        return min(ticks, GLIDE_TICKS_MAX) - self._ticks

    def _mirrored(self, value: int) -> bool:
        """Whether the mirror of the device shows the fader at `value` already: sending it again changes nothing."""
        mirrored = self._surface.mirror.strips[self.index]
        return mirrored.known and (mirrored.target if mirrored.moving else mirrored.fader) == value

    def _course(self) -> tuple[int, float, float]:
        """Where the fader glides and how: its target, smooth time and ease-in."""
        assert self.fader is not None, "only for a fader that is known"
        motion = self._surface.motion
        return self.fader, smooth_time(self._slow, motion), ease_in(motion)

    def connected(self) -> list[bytes]:
        """
        Everything the strip shows, for a device that was just connected. The fader glides to its place from
        FADER_REST (see `reveal()`): a device that was switched off and on again put its faders there before it was
        connected, without telling.
        """
        self.touched = self.steered = False
        self._position = None
        self._velocity = 0.0
        self._anchor = None
        return self._lights()

    def _lights(self) -> list[bytes]:
        """The messages for its LEDs, LCD and ring: what they show, or all off while it is `dark`."""
        if self.dark:
            return [
                *(protocol.led(self.index, button, Led.OFF) for button in self.leds),
                *(protocol.lcd_text(self.index, line, "") for line in range(2)),
                protocol.ring(self.index, 0),
            ]
        return [
            *(protocol.led(self.index, button, state) for button, state in self.leds.items()),
            *(self._lcd(line, text) for line, text in enumerate(self.shown_text)),
            protocol.ring(self.index, *self.ring, self.ring_center),
        ]

    def show_from(self, other: Strip, skip: frozenset[Maskable] = frozenset()) -> None:
        """
        Shows what `other` shows (see `VirtualStrip`): its LCD, LEDs and ring; the fader glides to its value. Not the
        parts in `skip`: a claim shows those.
        """
        if "color" not in skip:
            self.set_color(other.color)
        for line, text in enumerate(other.text):
            if not (line == 1 and "lcd" in skip):
                self.set_text(line, text)
        for button, state in other.leds.items():
            if CLAIMABLE_BUTTONS.get(button) not in skip:
                self.set_led(button, state)
        if "encoder" not in skip:
            self.set_ring(*other.ring, other.ring_center)
        self.set_controls(other._described, other.named)
        if "fader" in skip:
            return
        fraction = 0.0 if other.fader is None else from_device(other.fader, other._surface.motion)
        if fraction == 0.0:
            self.park()
        else:
            self.set_fader(fraction)


class VirtualStrip(Strip):
    """
    What the strip of a channel shows, wherever it is: the controller of the channel draws on it, and it passes that
    on to the strip of the device it is on (`target`), if any. A channel that no slot shows is on none, and shows
    everything again when it gets one (`bind()`). Its `index` is its place in the configuration.
    """

    def __init__(self, surface: Surface, index: int):
        super().__init__(surface, index)
        # its own messages never go to the device: those of `target` do
        self.shown = False
        self.target: Strip | None = None
        self.masked: frozenset[Maskable] = frozenset()
        """The parts a claim shows on the strip of the device: kept here, but not passed on."""

    def bind(self, target: Strip | None) -> None:
        """Puts it on the strip of the device (None: on none), which then shows what it shows."""
        self.target = target
        if target is not None:
            target.show_from(self, self.masked)

    def mask(self, parts: frozenset[Maskable]) -> None:
        """Lets a claim show these parts; those it gives back show what this strip shows again."""
        freed = self.masked - parts
        self.masked = parts
        if self.target is None:
            return
        for button, state in self.leds.items():
            if CLAIMABLE_BUTTONS.get(button) in freed:
                self.target.set_led(button, state)
        if "encoder" in freed:
            self.target.set_ring(*self.ring, self.ring_center)
        if "fader" in freed and self.fader is not None:
            self.target.set_fader(protocol.fader_fraction(self.fader))
        if "color" in freed:
            self.target.set_color(self.color)
        if "lcd" in freed:
            self.target.set_text(1, self.text[1])

    # what it shows is kept as `Strip` keeps it, but sent to `target` only (its index may be beyond the device's)

    def set_controls(self, controls: dict[str, str], name: str = "") -> None:
        self._described = dict(controls)
        self.named = name
        if self.target is not None:
            self.target.set_controls(controls, name)

    def set_led(self, button: Button, state: Led) -> None:
        self.leds[button] = state
        if self.target is not None and CLAIMABLE_BUTTONS.get(button) not in self.masked:
            self.target.set_led(button, state)

    def set_text(self, line: int, text: str) -> None:
        self.text[line] = text[: protocol.LCD_CELL_WIDTH]
        if self.target is not None and not (line == 1 and "lcd" in self.masked):
            self.target.set_text(line, text)

    def set_ring(self, position: int, mode: RingMode = RingMode.DOT, center: bool = False) -> None:
        self.ring = (position, mode)
        self.ring_center = center
        if self.target is not None and "encoder" not in self.masked:
            self.target.set_ring(position, mode, center)

    def set_color(self, color: Color) -> None:
        self.color = color
        if self.target is not None and "color" not in self.masked:
            self.target.set_color(color)

    def set_fader(self, fraction: float, slow: bool = False) -> None:
        self.fader = protocol.fader_value(fraction)
        if self.target is not None and "fader" not in self.masked:
            self.target.set_fader(fraction, slow)

    def set_meter(self, level: int) -> None:
        if self.target is not None and "meter" not in self.masked:
            self.target.set_meter(level)
