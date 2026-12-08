"""The leveling of the voice chat plugins in their tests: whether it can run here, and the peaks of a test tone."""

import asyncio
import ctypes.util
from collections.abc import Awaitable, Callable

from xtouch_daemon.audio.loudness import plugin_installed

CAN_LEVEL = ctypes.util.find_library("lilv-0") is not None and plugin_installed()
"""Whether a plugin finds lilv and the Autogain of LSP Plugins here, so it can level."""

type Do = Callable[[str], Awaitable[list[str]]]
"""Runs a command of a fake client, gives what it printed."""


async def peak(do: Do, command: str) -> float:
    """The peak of what the plugin made of a `tone` command of the fake client."""
    (line,) = await do(command)
    return float(line.removeprefix("tone "))


async def leveled(do: Do, command: str, check: Callable[[float], bool]) -> float:
    """Plays a `tone` until what comes out passes `check`: a plugin makes its levelers in a thread of its own."""
    level = 0.0
    for _ in range(100):
        if check(level := await peak(do, command)):
            return level
        await asyncio.sleep(0.05)
    raise AssertionError(f"{command}: {level}")
