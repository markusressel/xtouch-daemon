"""
Pacing of what goes to the X-Touch Extender. The device loses the end of a burst that is too large: measured, 921
bytes at once (the dark of all strips and the start of the test right after it) lost the colors and texts of strips 6
to 8, while the same messages with 3 ms after each SysEx all arrived. `Paced` sends up to `BURST_BYTES` at once, then
`BYTES_PER_SECOND`; a message waiting in the queue is replaced by a newer one for the same thing (a line of an LCD, the
colors, a fader, an LED, a ring, a meter), so a quick series of changes doesn't pile up.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from xtouch_daemon.hardware.transport import Transport

BURST_BYTES = 384
"""Bytes sent at once, without waiting: about half of what the device took in the measured burst."""
BYTES_PER_SECOND = 4000
"""Bytes a second after a burst: about the pace that lost nothing in the measurement (15 bytes every 3 ms)."""

_TOLERANCE = 1e-6
"""Bytes of budget a rounding error may lack."""
_MIN_WAIT = 0.001
"""Seconds a wait for budget takes at least."""
_SYSEX = bytes([0xF0, 0x00, 0x00, 0x66, 0x15])
_unique = itertools.count()


def target(message: bytes) -> tuple[int, ...]:
    """What a message sets, the same for a newer message of the same thing; unique for others."""
    if message.startswith(_SYSEX) and len(message) > 6:
        command = message[5]
        if command == 0x12:
            # a text: from its offset on (a line of a strip)
            return (0xF0, command, message[6])
        if command == 0x72:
            return (0xF0, command)
    elif len(message) == 3:
        status = message[0] & 0xF0
        if status == 0xE0:
            return (message[0],)
        if status in (0x90, 0xB0):
            return (message[0], message[1])
    elif len(message) == 2 and message[0] & 0xF0 == 0xD0:
        # a meter: its strip is the high nibble
        return (message[0], message[1] >> 4)
    return (-1, next(_unique))


class Paced:
    """A transport that paces what it writes to `inner` (see the module)."""

    def __init__(self, inner: Transport, burst: int = BURST_BYTES, rate: float = BYTES_PER_SECOND) -> None:
        self.inner = inner
        self.burst = burst
        self.rate = rate
        self._queue: dict[tuple[int, ...], bytes] = {}
        """The messages on their way, oldest first; a newer one for the same thing takes the place of the older."""
        self._budget = float(burst)
        self._at: float | None = None
        """When the budget was counted last."""
        self._timer: asyncio.TimerHandle | None = None
        self._empty = asyncio.Event()
        self._empty.set()

    @property
    def is_open(self) -> bool:
        return self.inner.is_open

    def write(self, data: bytes) -> None:
        self._queue[target(data)] = data
        self._empty.clear()
        if self._timer is None:
            self._pump()

    def _pump(self) -> None:
        self._timer = None
        loop = asyncio.get_running_loop()
        now = loop.time()
        if self._at is not None:
            self._budget = min(float(self.burst), self._budget + (now - self._at) * self.rate)
        self._at = now
        while self._queue:
            key, message = next(iter(self._queue.items()))
            missing = len(message) - self._budget
            if missing > _TOLERANCE:
                # at least a millisecond: a wait shorter than the clock can tell would come back with nothing more
                self._timer = loop.call_later(max(missing / self.rate, _MIN_WAIT), self._pump)
                return
            del self._queue[key]
            self._budget -= len(message)
            self.inner.write(message)
        self._empty.set()

    async def drain(self, max_wait: float = 1.0) -> None:
        """Waits until the queue is sent and `inner` drained, at most `max_wait` seconds in all."""
        loop = asyncio.get_running_loop()
        end = loop.time() + max_wait
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._empty.wait(), max_wait)
        await self.inner.drain(max(0.0, end - loop.time()))

    def close(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._queue.clear()
        self._empty.set()
        self.inner.close()
