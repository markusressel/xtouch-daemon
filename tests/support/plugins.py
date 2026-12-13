"""
The C plugins of the voice chats in their fake hosts (`integrations/*/test/fake_*.c`), against the daemon's bridge:
the host runs as a process that takes commands on stdin and prints what the plugin did.
"""

import asyncio
import contextlib
import os
import subprocess
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

from tests.support.waiting import until
from xtouch_daemon.voip.bridge import BridgeProvider


class PluginHost:
    """The fake host (Mumble, TeamSpeak) with the plugin, driven line by line."""

    def __init__(self, process: asyncio.subprocess.Process):
        self.process = process

    @classmethod
    async def start(cls, program: Path, library: Path, socket: Path) -> PluginHost:
        """Starts `program` with the plugin `library`, which connects to the bridge at `socket`."""
        process = await asyncio.create_subprocess_exec(
            str(program),
            str(library),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env={**os.environ, "XTOUCH_DAEMON_VOIP_SOCKET": str(socket)},
        )
        return cls(process)

    async def line(self) -> str:
        assert self.process.stdout is not None
        return (await asyncio.wait_for(self.process.stdout.readline(), 5)).decode().strip()

    async def do(self, command: str) -> list[str]:
        """Runs a command of the script, returns what it printed."""
        assert self.process.stdin is not None
        self.process.stdin.write(command.encode() + b"\n")
        await self.process.stdin.drain()
        output: list[str] = []
        while (line := await self.line()) != "ok":
            output.append(line)
        return output

    async def collect(self, expected: list[str], seconds: float = 5) -> None:
        """Runs `record` until all it printed together is `expected`: what the plugin asked of its host since."""
        output: list[str] = []
        for _ in range(int(seconds / 0.01)):
            output += await self.do("record")
            if output == expected:
                return
            await asyncio.sleep(0.01)
        raise AssertionError(f"record: {output}")


class RecordingBridge(BridgeProvider):
    """The bridge, keeping the lines of the plugin."""

    def __init__(self, path: Path):
        super().__init__(path)
        self.lines: list[bytes] = []

    def _receive(self, plugin: Any, line: bytes) -> bool:
        self.lines.append(line)
        return super()._receive(plugin, line)


@contextlib.asynccontextmanager
async def bridged(start: Callable[[Path], Awaitable[PluginHost]]) -> AsyncIterator[tuple[RecordingBridge, PluginHost]]:
    """
    The bridge on a socket, and the host `start` starts for it; at the end the host quits (it must exit cleanly) and
    the bridge stops.
    """
    # a short path: the one of a Unix socket has at most 107 bytes, which tmp_path may exceed
    with tempfile.TemporaryDirectory(prefix="xtd-") as directory:
        path = Path(directory) / "voip.sock"
        provider = RecordingBridge(path)
        task = asyncio.create_task(provider.run())
        await until(path.exists, seconds=5)
        host = await start(path)
        yield provider, host
        if host.process.returncode is None:
            assert await host.do("quit") == []
            assert await host.process.wait() == 0
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
