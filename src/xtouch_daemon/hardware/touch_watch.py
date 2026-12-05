"""
Faders whose touch sensor seems broken: a hand moves them, but the device never reports a touch, so the daemon takes
each move for one of the device's own and sends the fader back (see `surface.TOUCH_GRACE`). Such a fader works again
as one of the `touchless_faders`; the GUI offers that.

A single move without a touch proves nothing: the device moves its faders by itself after it was switched on, and a
working sensor can miss a finger that pushes the fader from below. So a fader is suspect only after SUSPECT_AFTER
moves in a row without a real touch in between, each far enough (MIN_TRAVEL), none of them with the faders of
other strips at the same time (CROWD): a hand moves one fader, the device all of them.
"""

import logging
from collections.abc import Iterable

from xtouch_daemon.hardware import protocol

_LOGGER = logging.getLogger(__name__)

SUSPECT_AFTER = 3
"""The moves without a touch, in a row, after which the touch sensor of a fader is suspect."""
MIN_TRAVEL = 0.05 * protocol.FADER_MAX
"""How far a move must take a fader from its value to count: less may be a bump, or the fader settling."""
CROWD = 3
"""The faders that move without a touch at the same time (within CROWD_WINDOW) as the device does, not a hand."""
CROWD_WINDOW = 1.0
"""Seconds within which moves of several faders count as at the same time."""


class TouchWatch:
    """Counts the moves of each fader that came without a touch, since its last touch (see the module)."""

    def __init__(self) -> None:
        self._moves: dict[int, list[float]] = {}
        """Per strip (from 0), when its fader moved far without a touch, since its last touch: the last few only."""

    def moved(self, index: int, travel: float, at: float) -> None:
        """
        The fader of strip `index` moved `travel` (in fader steps) from its value at `at` (the time of the event loop),
        and no touch came: it goes back.
        """
        if travel < MIN_TRAVEL:
            return
        before = index in self.suspects
        moves = self._moves.setdefault(index, [])
        moves.append(at)
        # enough to tell, with room for moves that turn out to be crowded
        del moves[: -SUSPECT_AFTER * 4]
        if not before and index in self.suspects:
            _LOGGER.warning(
                f"Fader {index + 1} moved {SUSPECT_AFTER} times without reporting a touch: its touch sensor may be "
                f"broken. `touchless_faders` of [device] makes it work without one."
            )

    def touched(self, index: int) -> None:
        """The device reported a touch of the fader of strip `index`: its sensor works."""
        if self._moves.pop(index, None) is not None:
            _LOGGER.debug(f"Fader {index + 1} reported a touch: its sensor works")

    @property
    def suspects(self) -> frozenset[int]:
        """The strips (from 0) whose fader moved SUSPECT_AFTER times without a touch, alone each time."""
        return frozenset(index for index in self._moves if self._alone(index) >= SUSPECT_AFTER)

    def _alone(self, index: int) -> int:
        """The moves of the fader of strip `index` that no others made at the same time (see CROWD)."""
        return sum(1 for at in self._moves[index] if self._others_at(index, at) < CROWD - 1)

    def _others_at(self, index: int, at: float) -> int:
        """The faders other than that of strip `index` that moved without a touch within CROWD_WINDOW of `at`."""
        return sum(1 for other, moves in self._moves.items() if other != index and _near(moves, at))


def _near(moves: Iterable[float], at: float) -> bool:
    return any(abs(moved - at) <= CROWD_WINDOW for moved in moves)
