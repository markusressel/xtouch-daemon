"""
The programs of bindings, run for real: small shell scripts that set nothing and print what the tests want.
"""

import asyncio
import sys

import pytest

from xtouch_daemon.system.commands import CommandError, Commands, SimulatedCommands

pytestmark = pytest.mark.looptime(False)

SH = "/bin/sh"


async def test_a_program_runs_to_its_end() -> None:
    await Commands().run([SH, "-c", "exit 0"])


async def test_a_failing_program_says_why_with_its_last_line_of_errors() -> None:
    with pytest.raises(CommandError, match=r"^/bin/sh failed \(3\): no display DP-1$"):
        await Commands().run([SH, "-c", "echo usage >&2; echo 'no display DP-1' >&2; exit 3"])
    with pytest.raises(CommandError, match=r"^/bin/sh failed \(1\)$"):
        await Commands().run([SH, "-c", "exit 1"])


async def test_a_watch_that_is_cancelled_is_killed_and_waited_for() -> None:
    commands = Commands()
    seen = asyncio.Event()

    async def watch() -> None:
        async for _ in commands.lines([SH, "-c", "echo 0.5; exec sleep 30"]):
            seen.set()

    task = commands.start(watch(), "watch")
    await asyncio.wait_for(seen.wait(), 5)
    task.cancel()
    await commands.wait_closed()
    assert task.cancelled()


async def test_the_twin_watches_but_sets_nothing() -> None:
    commands = SimulatedCommands()
    assert commands.simulated
    assert not Commands().simulated
    # a program that would fail if it ran
    await commands.run([sys.executable, "-c", "raise SystemExit(1)"])
    assert [line async for line in commands.lines([SH, "-c", "echo 0.5"])] == ["0.5"]
    assert await commands.output([SH, "-c", "echo 0.5"], 5) == "0.5\n"
