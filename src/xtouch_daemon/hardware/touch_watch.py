"""
Which touch sensors of the faders fail, learned from what they report: a fader whose sensor fails is marked, and
works as one of the `touchless_faders` while `auto_touchless` is on (see `Surface.touchless`).

A sensor fails in two ways, and both are seen:

- It misses a touch: a hand moves the fader, but no touch comes within `surface.TOUCH_GRACE` (a touch that comes
  late is a touch). Not every such move counts: one too short (MIN_TRAVEL) may be a bump, and moves of several
  faders at the same time (CROWD) are the device's own, after it was switched on.
- It sticks on: a touch stays without a move for STUCK_AFTER, and again for each STUCK_AFTER after that. A finger
  rests that long on a fader seldom.

A touch that ends with a release is a sensor that works. No single observation decides: each fader has a record of
what its sensor did, in which older observations weigh less (DECAY). A fader is marked once the failures make
MARK_AT of its record, and trusted again once they are down to TRUST_AT; a new fader starts trusted, as if its sensor
had worked PRIOR_WORKED times. So a working sensor whose finger rests for once keeps its trust, a new sensor that
misses touches is marked after about 3 misses, and a marked sensor that works again counts again after about 6
touches. Every mark and every trust again is logged, with the record that decided it.

The records are kept per device (by its name) and can be kept across restarts (`export()`, `restore()`, `on_change`).
"""

import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal

from xtouch_daemon.hardware import protocol

_LOGGER = logging.getLogger(__name__)

MIN_TRAVEL = 0.05 * protocol.FADER_MAX
"""How far a move must take a fader from its value to count: less may be a bump, or the fader settling."""
CROWD = 3
"""The faders that move without a touch at the same time (within CROWD_WINDOW) as the device does, not a hand."""
CROWD_WINDOW = 1.0
"""Seconds within which moves of several faders count as at the same time; a miss counts only after them."""
STUCK_AFTER = 10.0
"""Seconds a touch stays without a move until it counts as a sensor that sticks, and again after each as long."""
DECAY = 0.9
"""What an observation of a fader leaves of the weight of the ones before it."""
PRIOR_WORKED = 3.0
"""The touches a new fader is trusted with, as if its sensor had worked that often."""
MARK_AT = 0.5
"""The share of failures in the record of a fader at which it is marked."""
TRUST_AT = 0.25
"""The share of failures in the record of a marked fader at which it is trusted again."""

type Observation = Literal["worked", "missed", "stuck"]


@dataclass(frozen=True)
class Record:
    """What the sensor of a fader did lately, each observation weighed by its age (see DECAY)."""

    worked: float = PRIOR_WORKED
    """Touches that ended with a release."""
    missed: float = 0.0
    """Moves of a hand without a touch."""
    stuck: float = 0.0
    """Touches that stayed STUCK_AFTER without a move."""
    marked: bool = False

    @property
    def failing(self) -> float:
        """The share of failures, 0..1 (with half a failure and half a touch more, so no count alone is certain)."""
        failures = self.missed + self.stuck
        return (failures + 0.5) / (self.worked + failures + 1)

    def observe(self, observation: Observation) -> Record:
        """The record after one more observation: the others weigh less."""
        record = Record(self.worked * DECAY, self.missed * DECAY, self.stuck * DECAY, self.marked)
        return replace(record, **{observation: getattr(record, observation) + 1})

    def __str__(self) -> str:
        return (
            f"worked {self.worked:.1f}, missed a touch {self.missed:.1f}, stuck {self.stuck:.1f}: "
            f"{self.failing:.0%} failures"
        )


class TouchWatch:
    """See the module: the records of the faders of the device `device`, and which are marked."""

    def __init__(self, device: str = "") -> None:
        self.device = device
        """The name of the device whose faders are watched: each has its own records."""
        self.on_change: Callable[[], None] = lambda: None
        """Called after each change of a record, e.g. to keep them (`export()`)."""
        self.on_mark: Callable[[int, bool], None] = lambda index, marked: None
        """Called when a fader (from 0) is marked (True) or trusted again (False)."""
        self._records: dict[str, dict[int, Record]] = {}
        self._misses: list[tuple[int, float]] = []
        """The misses of the last CROWD_WINDOWs, by strip and time: those not yet counted and those before them."""
        self._counted = -math.inf
        """Up to when the misses are counted."""

    @property
    def records(self) -> dict[int, Record]:
        """The records of the faders of `device` that were observed, by strip (from 0)."""
        return self._records.setdefault(self.device, {})

    @property
    def marked(self) -> frozenset[int]:
        """The strips (from 0) of `device` whose fader's sensor fails."""
        return frozenset(index for index, record in self.records.items() if record.marked)

    def moved(self, index: int, travel: float, at: float) -> None:
        """
        A hand moved the fader of strip `index` by `travel` (in fader steps) at `at` (the time of the event loop), and
        no touch came. It counts only once `settle()` is past CROWD_WINDOW after it.
        """
        if travel >= MIN_TRAVEL:
            self._misses.append((index, at))

    def settle(self, now: float) -> None:
        """Counts the misses older than CROWD_WINDOW that no others made at the same time (see CROWD)."""
        due = [(index, at) for index, at in self._misses if self._counted < at <= now - CROWD_WINDOW]
        for index, at in due:
            if self._others_at(index, at) < CROWD - 1:
                self.observe(index, "missed")
        if due:
            self._counted = max(at for _, at in due)
        self._misses = [(index, at) for index, at in self._misses if at > now - 2 * CROWD_WINDOW]

    def _others_at(self, index: int, at: float) -> int:
        return len({other for other, moved in self._misses if other != index and abs(moved - at) <= CROWD_WINDOW})

    def observe(self, index: int, observation: Observation) -> None:
        """What the sensor of the fader of strip `index` did; marks it or trusts it again when that decides."""
        before = self.records.get(index, Record())
        record = before.observe(observation)
        _LOGGER.debug(f"Fader {index + 1}: its touch sensor {_WHAT[observation]} ({record})")
        if not record.marked and record.failing >= MARK_AT:
            record = replace(record, marked=True)
            _LOGGER.warning(
                f"Fader {index + 1}: its touch sensor fails ({record}), last it {_WHAT[observation]}: marked"
            )
        elif record.marked and record.failing <= TRUST_AT:
            record = replace(record, marked=False)
            _LOGGER.info(f"Fader {index + 1}: its touch sensor works again ({record}): no longer marked")
        self.records[index] = record
        self.on_change()
        if record.marked != before.marked:
            self.on_mark(index, record.marked)

    def export(self) -> dict[str, dict[str, dict[str, Any]]]:
        """The records of every device, as JSON: by device name and fader number (from 1)."""
        return {
            device: {str(index + 1): asdict(record) for index, record in sorted(records.items())}
            for device, records in self._records.items()
            if records
        }

    def restore(self, data: Mapping[str, Any]) -> None:
        """The records of `export()`; what doesn't fit is left out."""
        for device, records in data.items():
            if not isinstance(records, Mapping):
                continue
            restored: dict[int, Record] = {}
            for number, fields in records.items():
                try:
                    index = int(number) - 1
                    record = Record(
                        float(fields["worked"]), float(fields["missed"]), float(fields["stuck"]), bool(fields["marked"])
                    )
                except KeyError, TypeError, ValueError:
                    continue
                if 0 <= index < protocol.STRIPS:
                    restored[index] = record
            self._records[str(device)] = restored


_WHAT: dict[Observation, str] = {
    "worked": "worked (a touch, then a release)",
    "missed": "missed a touch (a hand moved the fader without one)",
    "stuck": f"stuck (a touch without a move for {STUCK_AFTER:.0f} s)",
}
