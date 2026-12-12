"""
What a volume bar does with the mouse, the wheel and the keys, as pure functions: the volume bars of the mixer
(`XTouch.Controls/VolumeBar.qml`, for a volume and for a balance) ask them through `gui/quick/volume.py`.

A drag moves the value by how far the mouse moves, from where the press was: a click alone changes nothing. The
whole bar spans the whole range; with Shift a drag is five times finer. Near the notch (100 % of a volume, the middle
of a balance) a drag snaps to it (a detent); with Shift it doesn't. The wheel and the arrow keys step by `STEP`, Shift
by `FINE_STEP`, Page Up and Page Down by `PAGE_STEP`, each to the next multiple of the step: from 72 % a step up is
75 %, so the steps meet the notch.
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
    """The values of a bar, in percent: from `minimum` to `maximum`, the notch at `unity`."""

    minimum: int
    maximum: int
    unity: int

    def clamp(self, value: float) -> float:
        return max(float(self.minimum), min(float(self.maximum), value))

    def dragged(self, start: float, moved: float, width: float, fine: bool = False) -> int:
        """
        The value after a drag of `moved` px along a bar `width` px wide that started at `start`: the whole width
        spans the range. Snaps to `unity` within `DETENT`, except a `fine` drag (Shift).
        """
        if width <= 0:
            return round(self.clamp(start))
        span = self.maximum - self.minimum
        value = self.clamp(start + moved / width * span * (FINE_DRAG if fine else 1))
        if not fine and abs(value - self.unity) <= DETENT:
            return self.unity
        return round(value)

    def ticks(self, step: int = TICK) -> list[int]:
        """The ticks under the bar: every `step` from `unity` both ways, within the range (0 to 150 by 25)."""
        below = range(self.unity - step, self.minimum - 1, -step)
        above = range(self.unity, self.maximum + 1, step)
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
