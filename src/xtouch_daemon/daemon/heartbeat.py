"""
The heartbeat of the event loop: a task that ticks every second. While systemd watches the daemon (`WatchdogSec=` of
the unit), each tick tells it `WATCHDOG=1`, so a loop that blocks or hangs stops the ticks, and systemd restarts the
daemon. Each tick also measures how late it woke up (the lag of the loop), for the log and the metrics.

The ticks say only that the loop runs, not that its parts are well: a sound server or broker that is gone must not
restart the daemon, which waits for them anyway.
"""

import asyncio
import logging
from collections.abc import Callable

from xtouch_daemon.system import systemd

_LOGGER = logging.getLogger(__name__)

TICK = 1.0
"""Seconds between two ticks; shorter when systemd wants to hear from the daemon more often."""
LAG_WARNING = 0.5
"""Seconds a tick may come late before the log says that the loop was blocked."""


class Heartbeat:
    def __init__(self, watchdog: float | None, clock: Callable[[], float] | None = None):
        """
        `watchdog`: seconds within which systemd wants `WATCHDOG=1` (`systemd.watchdog_seconds()`), None for no
        watchdog. `clock` measures the lag (by default the time of the event loop).
        """
        self.watchdog = watchdog
        self.interval = min(TICK, watchdog / 3) if watchdog is not None else TICK
        self._clock = clock
        self.lag = 0.0
        """Seconds the last tick came late."""
        self.longest = 0.0
        """The longest lag since the daemon started, in seconds."""

    async def run(self) -> None:
        clock = self._clock or asyncio.get_running_loop().time
        while True:
            if self.watchdog is not None:
                systemd.notify("WATCHDOG=1")
            before = clock()
            await asyncio.sleep(self.interval)
            self.lag = max(0.0, clock() - before - self.interval)
            self.longest = max(self.longest, self.lag)
            if self.lag >= LAG_WARNING:
                _LOGGER.warning(f"The event loop was blocked for {self.lag:.1f} s")
