"""
The heartbeat tells systemd's watchdog that the event loop runs, and measures how late the loop is.
"""

import asyncio
import itertools
import logging

import pytest

from xtouch_daemon.daemon import heartbeat as heartbeat_module
from xtouch_daemon.daemon.heartbeat import Heartbeat
from xtouch_daemon.system import systemd


@pytest.fixture
def pings(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The times of the event loop at which the heartbeat told systemd `WATCHDOG=1`."""
    sent: list[float] = []

    def notify(*states: str) -> bool:
        assert states == ("WATCHDOG=1",)
        sent.append(asyncio.get_running_loop().time())
        return True

    monkeypatch.setattr(heartbeat_module.systemd, "notify", notify)
    return sent


@pytest.mark.parametrize(("watchdog", "interval"), [(30.0, 1.0), (1.5, 0.5)])
async def test_the_watchdog_hears_from_the_loop_in_time(pings: list[float], watchdog: float, interval: float) -> None:
    start = asyncio.get_running_loop().time()
    task = asyncio.create_task(Heartbeat(watchdog).run())
    await asyncio.sleep(interval * 3 + interval / 2)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    assert [ping - start for ping in pings] == [0.0, interval, interval * 2, interval * 3]


async def test_no_watchdog_no_pings(pings: list[float]) -> None:
    task = asyncio.create_task(Heartbeat(None).run())
    await asyncio.sleep(5)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    assert pings == []


async def test_a_blocked_loop_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    # the ticks come 0.2 s, then 2 s late
    times = itertools.chain([0.0, 1.2, 1.2, 4.2], itertools.repeat(4.2))
    heartbeat = Heartbeat(None, clock=lambda: next(times))
    task = asyncio.create_task(heartbeat.run())
    await asyncio.sleep(2.5)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    assert heartbeat.longest == pytest.approx(2.0)
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert warnings == ["The event loop was blocked for 2.0 s"]


def test_systemd_asks_for_the_watchdog_only_with_its_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WATCHDOG_USEC", raising=False)
    monkeypatch.delenv("WATCHDOG_PID", raising=False)
    assert systemd.watchdog_seconds() is None
    monkeypatch.setenv("WATCHDOG_USEC", "30000000")
    assert systemd.watchdog_seconds() == 30.0
    # meant for another process, e.g. the one that started the daemon
    monkeypatch.setenv("WATCHDOG_PID", "1")
    assert systemd.watchdog_seconds() is None
