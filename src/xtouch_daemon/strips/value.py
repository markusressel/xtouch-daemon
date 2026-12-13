"""
What the bindings of programs of your own do on a strip (`config.bindings`): a value that `set` changes and `watch`
or `poll` tells (`CommandValue`, a `BoundValue` as the values of entities are), the lines of a `watch` or a `poll`
(`WatchedLine`, `feed_lines()`), a program a button runs (`run_program()`), and how a line becomes a value, an LED, a
color or a level. `ValueSource` is what has values for the faders and encoders of `[controls]`: a `custom` channel.
The same for entities of Home Assistant is in `strips.entity`.
"""

import asyncio
import contextlib
import logging
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol, get_args

from xtouch_daemon.config.bindings import EntityValueBinding, Feed, ValueBinding, fill, format_value
from xtouch_daemon.config.values import ColorName
from xtouch_daemon.hardware.protocol import Led, RingMode
from xtouch_daemon.strips.knobs import ring_position
from xtouch_daemon.system.commands import CommandError, Commands
from xtouch_daemon.system.tasks import contained

_LOGGER = logging.getLogger(__name__)

ECHO_WAIT = 2.0
"""
Seconds after a value was set in which what it follows may still tell values on the way to it: a program that fades
(the brightness of a screen), a light that dims over a transition. Until it tells the value that was set, or this time
is over, the value stays where the hand put it, and the motor of the fader keeps still.
"""
ECHO_NEAR = 0.01
"""The share of the range within which a value it follows is the one that was set (the program may round it)."""
WATCH_RESTART = 5.0
"""Seconds before a `watch` program that ended or could not start runs again."""
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
LIT = frozenset({"on", "1", "true", "yes"})
"""The lines of a `watch` that light an LED; `flash` flashes it, anything else turns it off."""
COLOR_NAMES: frozenset[str] = frozenset(get_args(ColorName))


def value_text(value: float) -> str:
    """A value for `{value}`: without an exponent and without trailing zeros, e.g. `0.6`, `42`."""
    return f"{round(value, 6):.6f}".rstrip("0").rstrip(".")


def parse_value(line: str) -> float | None:
    """The first number of a line that `watch` printed, e.g. 0.6 of `0.60` or of `brightness: 0.60`."""
    match = NUMBER.search(line)
    return float(match.group()) if match is not None else None


def led_of_line(line: str) -> Led:
    """An LED for a line of a `watch`: on for `on`, `1`, `true`, `yes`, flashing for `flash`, else off (any case)."""
    word = line.strip().lower()
    if word == "flash":
        return Led.FLASH
    return Led.ON if word in LIT else Led.OFF


def color_of_line(line: str) -> ColorName | None:
    """The color a line of a `watch` names (any case), None for a line that is no color name."""
    word = line.strip().lower()
    return word if word in COLOR_NAMES else None  # type: ignore[return-value]


def level_of_line(line: str, low: float, high: float) -> float | None:
    """Where the number of a line of a `watch` is between `low` and `high`, from 0 to 1; None without a number."""
    number = parse_value(line)
    if number is None:
        return None
    return max(0.0, min(1.0, (number - low) / (high - low)))


def run_program(commands: Commands, argv: Sequence[str], what: str) -> None:
    """Runs a program in a task of `commands`, to its end; a problem is logged as a warning, for `what`."""

    async def run() -> None:
        try:
            await commands.run(argv)
        except CommandError as e:
            _LOGGER.warning(f"{what}: {e}")

    commands.start(run(), f"{what}: run")


async def watch_lines(commands: Commands, argv: Sequence[str], what: str, on_line: Callable[[str], None]) -> None:
    """
    Runs a `watch` program and calls `on_line` with each line it prints, until cancelled: again WATCH_RESTART seconds
    after it ended or could not start.
    """
    while True:
        try:
            async for line in commands.lines(argv):
                with contained(f"{what}: a line of the watch"):
                    on_line(line)
            _LOGGER.warning(f"{what}: {argv[0]} (watch) ended, again in {WATCH_RESTART:g} s")
        except CommandError as e:
            _LOGGER.warning(f"{what}: watch: {e}, again in {WATCH_RESTART:g} s")
        await asyncio.sleep(WATCH_RESTART)


def last_line(output: str) -> str:
    """The line a run of a `poll` gives: the last one with text, stripped; "" for none."""
    return next((line.strip() for line in reversed(output.splitlines()) if line.strip()), "")


async def poll_lines(
    commands: Commands,
    argv: Sequence[str],
    every: float,
    what: str,
    on_line: Callable[[str], None],
    failed: str | None = None,
    wake: asyncio.Event | None = None,
) -> None:
    """
    Runs a `poll` program every `every` seconds, each run to its end, and calls `on_line` with the last line it
    printed (`last_line()`), until cancelled. A run that takes longer than `every` is killed, so runs never overlap. A
    failed run gives the line `failed` (None: no line); it is logged as a warning, the same failure again only after a
    run that worked. `wake`, when set, starts the next run at once (after the one that runs, if one does).
    """
    loop = asyncio.get_running_loop()
    failure: str | None = None
    while True:
        started = loop.time()
        if wake is not None:
            wake.clear()
        try:
            output = await commands.output(argv, every)
        except CommandError as e:
            if str(e) != failure:
                _LOGGER.warning(f"{what}: poll: {e}")
            failure = str(e)
            if failed is not None:
                on_line(failed)
        else:
            failure = None
            on_line(last_line(output))
        await _rest(max(0.0, started + every - loop.time()), wake)


async def _rest(seconds: float, wake: asyncio.Event | None) -> None:
    """Waits `seconds`, or until `wake` is set."""
    if wake is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(wake.wait(), seconds)


async def feed_lines(
    commands: Commands,
    feed: Feed,
    what: str,
    on_line: Callable[[str], None],
    failed: str | None = None,
    wake: asyncio.Event | None = None,
) -> None:
    """
    The lines of a `watch` (`watch_lines()`) or of a `poll` (`poll_lines()`, a failed run gives `failed`, `wake` runs
    it at once) to `on_line`, until cancelled.
    """
    if feed.every is None:
        await watch_lines(commands, feed.argv, what, on_line)
    else:
        await poll_lines(commands, feed.argv, feed.every, what, on_line, failed, wake)


class Feeding:
    """A running `watch` or `poll` (`feed_lines()`) in a task of `commands`, until `close()`."""

    def __init__(
        self, commands: Commands, feed: Feed, what: str, on_line: Callable[[str], None], failed: str | None = None
    ):
        self._wake = asyncio.Event()
        self._task = commands.start(
            feed_lines(commands, feed, what, on_line, failed, self._wake), f"{what}: {feed.option}"
        )

    def poll(self) -> None:
        """Runs a `poll` now instead of after the rest of `every`, e.g. after a button changed what it prints."""
        self._wake.set()

    def close(self) -> None:
        self._task.cancel()


class WatchedLine:
    """
    The newest line of a `watch` or a `poll` program, for as long as it lives (until `close()`; see `feed_lines()`).
    Its listeners are called when the line changed. `strips.entity.EntityLine` is the same for an entity.
    """

    def __init__(self, feed: Feed, commands: Commands, what: str, failed: str | None = None):
        """`failed`: the line a failed run of a `poll` gives; None: it gives none, the line stays."""
        self.feed = feed
        self.source: tuple[object, ...] = ("program", feed)
        """What it shows the lines of: the same source, the same lines."""
        self.line: str | None = None
        """The line the program printed last; None before the first."""
        self.listeners: list[Callable[[], None]] = []
        self._feeding = Feeding(commands, feed, what, self._printed, failed)

    def _printed(self, line: str) -> None:
        if line != self.line:
            self.line = line
            for listener in list(self.listeners):
                listener()

    def poll(self) -> None:
        """Runs a `poll` now (see `Feeding.poll()`); nothing for a `watch`."""
        self._feeding.poll()

    def close(self) -> None:
        self._feeding.close()


class BoundValue:
    """
    A value a fader or an encoder sets: of programs of your own (`CommandValue`), or of an entity of Home Assistant
    (`strips.entity.EntityValue`). A move or a turn changes it at once; it is applied (`_apply()`) with the newest value
    only, as programs and services are slower than hands. Its listeners are called when it changed: by a hand, or by
    what it follows (`_follow()`). `what` names it in the log.
    """

    def __init__(
        self,
        binding: ValueBinding | EntityValueBinding,
        commands: Commands,
        encoder_step: int,
        what: str,
        low: float,
        high: float,
    ):
        self.binding = binding
        self.commands = commands
        self.what = what
        self._encoder_step = encoder_step
        self.low, self.high = low, high
        self.step = self._step()
        self.value: float | None = (self.low + self.high) / 2 if commands.simulated else None
        """The value: the one set last, or the one it follows; None before either."""
        self._touches = 0
        """How many faders that set it are under a finger (two slots can show one value)."""
        self.listeners: list[Callable[[], None]] = []
        self._wanted: float | None = None
        """The value to set next, None while there is none."""
        self._setter: asyncio.Task[None] | None = None
        self._failed = False
        """Whether the newest value could not be applied: then what it follows tells the value at once."""
        self._echo: tuple[float, float] | None = None
        """The value set last and until when what it follows may still be on its way to it (see ECHO_WAIT)."""

    def _step(self) -> float:
        step = self.binding.step
        return step if step is not None else (self.high - self.low) * self._encoder_step / 100

    def set_range(self, low: float, high: float) -> None:
        """Another range (an entity told its own): the step follows it."""
        self.low, self.high = low, high
        self.step = self._step()

    def fraction(self) -> float | None:
        """Where the value is between `min` and `max`: 0 at the bottom, 1 at the top."""
        if self.value is None:
            return None
        return max(0.0, min(1.0, (self.value - self.low) / (self.high - self.low)))

    def ring(self) -> tuple[int, RingMode]:
        fraction = self.fraction()
        return (0, RingMode.DOT) if fraction is None else (ring_position(fraction), RingMode.WRAP)

    def ends(self) -> bool:
        """
        Whether the two LEDs at the ends of the ring light: while the value is at `push`, within half a step (a program
        may tell it rounded, e.g. `1.00`).
        """
        push = self.binding.push
        return push is not None and self.value is not None and abs(self.value - push) <= self.step / 2

    def text(self) -> str:
        """The value for the LCD, in `format`; empty while it is not known."""
        return "" if self.value is None else format_value(self.binding.format, self.value)

    # -- hands ----------------------------------------------------------------------------------------------------

    @property
    def touched(self) -> bool:
        """Whether a fader that sets it is under a finger."""
        return self._touches > 0

    def touch(self, touched: bool) -> None:
        """A finger on a fader that sets it (True) or off it (False): it is touched while any finger is on one."""
        self._touches = self._touches + 1 if touched else max(0, self._touches - 1)

    def turn(self, steps: int) -> None:
        """Changes the value by `step` per step: from the value, else from `push`, else from `min`."""
        start = self.value if self.value is not None else self.binding.push
        self.set((start if start is not None else self.low) + steps * self.step)

    def push(self, pressed: bool) -> None:
        if pressed and self.binding.push is not None:
            self.set(self.binding.push)

    def moved(self, fraction: float) -> None:
        # in steps of 0.1 % of the range: finer than a hand, and no noise of the fader's resolution in the value
        self.set(self.low + round(fraction, 3) * (self.high - self.low))

    # -- applying it ----------------------------------------------------------------------------------------------

    def set(self, value: float) -> None:
        """Sets the value (between `min` and `max`): at once here, applied as soon as the one before is."""
        self.value = self._wanted = round(max(self.low, min(self.high, value)), 6)
        if self._setter is None:
            self._setter = self.commands.start(self._set(), f"{self.what}: set")
        self._changed()

    def _changed(self) -> None:
        for listener in list(self.listeners):
            listener()

    async def _set(self) -> None:
        try:
            while (value := self._wanted) is not None:
                self._wanted = None
                await self._apply(value)
        finally:
            self._setter = None
        if self.value is not None and not self._failed:
            self._echo = (self.value, asyncio.get_running_loop().time() + ECHO_WAIT)
        self._settled()

    def _settled(self) -> None:
        """The newest value is applied (or it failed): what it follows may say another one now."""

    async def _apply(self, value: float) -> None:
        """Applies the value (runs `set`, calls the service); a problem is logged."""
        raise NotImplementedError

    def _follow(self, value: float | None) -> None:
        """What it follows says the value is `value` (None: not known)."""
        # while a value is set or the fader is under a finger, the hand knows better
        if self._on_the_way(value):
            return
        if value != self.value and self._setter is None and not self.touched:
            self.value = value
            self._changed()

    def _on_the_way(self, value: float | None) -> bool:
        """Whether `value` is one on the way to the value set last (see ECHO_WAIT): it doesn't count."""
        if self._echo is None or value is None:
            return False
        wanted, until = self._echo
        if abs(value - wanted) <= ECHO_NEAR * (self.high - self.low):
            # arrived: from now on it tells the value again
            self._echo = None
            return False
        if asyncio.get_running_loop().time() >= until:
            self._echo = None
            return False
        return True

    def close(self) -> None:
        if self._setter is not None:
            self._setter.cancel()


class CommandValue(BoundValue):
    """
    A value that programs of your own set and watch (`ValueBinding`): `set` runs with the newest value, `watch` or
    `poll` prints it. `placeholders` fill the programs (`{target}`).
    """

    binding: ValueBinding

    def __init__(
        self,
        binding: ValueBinding,
        commands: Commands,
        encoder_step: int,
        what: str,
        placeholders: Mapping[str, str] | None = None,
    ):
        super().__init__(binding, commands, encoder_step, what, binding.min, binding.max)
        self.placeholders = dict(placeholders or {})
        feed = binding.feed
        self._watcher = (
            Feeding(commands, feed.filled(**self.placeholders), what, self._printed) if feed is not None else None
        )

    async def _apply(self, value: float) -> None:
        argv = fill(self.binding.set, **self.placeholders, value=value_text(value))
        try:
            await self.commands.run(argv)
            self._failed = False
        except CommandError as e:
            self._failed = True
            _LOGGER.warning(f"{self.what}: setting {value_text(value)}: {e}")

    def _printed(self, line: str) -> None:
        if (value := parse_value(line)) is not None:
            self._follow(value)

    def poll(self) -> None:
        """Runs a `poll` now (see `Feeding.poll()`); nothing for a `watch` or without one."""
        if self._watcher is not None:
            self._watcher.poll()

    def close(self) -> None:
        super().close()
        if self._watcher is not None:
            self._watcher.close()


class ValueSource(Protocol):
    """
    What has values for the faders and encoders of `[controls]` (`{ channel = "..." }`): a `custom` channel. Its
    values change when it switches to another target; then it calls its listeners.
    """

    listeners: list[Callable[[], None]]
    """Called when the values are others (the target switched)."""

    def fader_value(self) -> BoundValue | None:
        """The value of its fader, None without one."""
        ...

    def encoder_value(self) -> BoundValue | None:
        """The value of its own encoder, None without one (an encoder of `[controls]` takes the fader's then)."""
        ...
