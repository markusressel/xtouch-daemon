"""
The processes the tests started.
"""

import asyncio
import contextlib
from pathlib import Path


class FakeProcess:
    """A process of a long-running program that starts nothing: the test feeds its output (`stdout.feed_data`)."""

    def __init__(self, code: int = 0) -> None:
        self.stdout = asyncio.StreamReader()
        self.returncode: int | None = None
        self._code = code

    async def wait(self) -> int:
        self.returncode = self._code
        return self._code

    def kill(self) -> None:
        self.stdout.feed_eof()


def child_processes() -> set[int]:
    """The processes this one started that are not waited for yet: running, or ended (zombies)."""
    children: set[int] = set()
    for thread in Path("/proc/self/task").iterdir():
        # a thread may end meanwhile
        with contextlib.suppress(FileNotFoundError):
            children.update(int(pid) for pid in (thread / "children").read_text().split())
    return children
