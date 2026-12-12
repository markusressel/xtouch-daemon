"""
What a volume bar does with the mouse, the wheel and the keys, as pure functions: the volume bars of the mixer
(`XTouch.Controls/VolumeBar.qml`, for a volume and for a balance) ask them through `gui/quick/volume.py`.

A drag moves the value by how far the mouse moves, from where the press was: a click alone changes nothing. The
whole bar spans what it shows (the range, or more in a group of bars); with Shift a drag is five times finer. Near the
notch (100 % of a volume, the middle of a balance) a drag snaps to it (a detent); with Shift it doesn't. The wheel
and the arrow keys step by `STEP`, Shift by `FINE_STEP`, Page Up and Page Down by `PAGE_STEP`, each to the next
multiple of the step: from 72 % a step up is 75 %, so the steps meet the notch.
"""

import math
from dataclasses import dataclass

STEP = 5
"""A step of the wheel or of an arrow key, in percent."""
FINE_STEP = 1
"""A step with Shift held, in percent."""
PAGE_STEP = 10
"""A step of Page Up or Page Down, in percent."""
FINE_DRAG = 0.2
"""How much a drag with Shift moves, of a plain drag."""
TICK = 25
"""The distance of the ticks under a volume bar, in percent: a quarter of 100 %."""
DETENT = 2
"""How close to the notch a drag snaps to it, in percent."""


@dataclass(frozen=True)
class Range:
    """
    The values of a bar, in percent: from `minimum` to `maximum`, the notch at `unity`. The bar may show more than it
    takes, from `start` to `end` (by default the same): the bars of a group share where they start and end, so their
    notches line up, and each takes only its own range.
    """

    minimum: int
    maximum: int
    unity: int
    start: int | None = None
    end: int | None = None

    @property
    def shown(self) -> tuple[int, int]:
        """What the whole width of the bar shows: from `start` to `end`, at least the range itself."""
        start = self.minimum if self.start is None else min(self.start, self.minimum)
        end = self.maximum if self.end is None else max(self.end, self.maximum)
        return start, end

    def clamp(self, value: float) -> float:
        return max(float(self.minimum), min(float(self.maximum), value))

    def dragged(self, start: float, moved: float, width: float, fine: bool = False) -> int:
        """
        The value after a drag of `moved` px along a bar `width` px wide that started at `start`: the whole width
        spans what it shows (`shown`), so the value moves with the mouse. Snaps to `unity` within `DETENT`, except a
        `fine` drag (Shift).
        """
        if width <= 0:
            return round(self.clamp(start))
        low, high = self.shown
        span = high - low
        value = self.clamp(start + moved / width * span * (FINE_DRAG if fine else 1))
        if not fine and abs(value - self.unity) <= DETENT:
            return self.unity
        return round(value)

    def ticks(self, step: int = TICK) -> list[int]:
        """The ticks under the bar: every `step` from `unity` both ways, over what it shows (0 to 150 by 25)."""
        low, high = self.shown
        below = range(self.unity - step, low - 1, -step)
        above = range(self.unity, high + 1, step)
        return sorted([*below, *above])

    def stepped(self, value: float, steps: int, step: int) -> int:
        """
        The value `steps` steps of `step` up (or down, below 0) from `value`: the first step goes to the next multiple
        of `step`, so 72 goes up to 75 and down to 70 by 5.
        """
        if steps == 0 or step <= 0:
            return round(self.clamp(value))
        if steps > 0:
            target = math.floor(value / step + 1e-9) * step + steps * step
        else:
            target = math.ceil(value / step - 1e-9) * step + steps * step
        return round(self.clamp(target))


def balance_text(percent: float) -> str:
    """A balance as the mixer writes it: `Centered`, or how far to one side, e.g. `20 % left`."""
    value = round(percent)
    if value == 0:
        return "Centered"
    return f"{abs(value)} % {'left' if value < 0 else 'right'}"
