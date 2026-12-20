"""
When a new stream has its volume (`Stream.ready`). Until WirePlumber gave a new stream the volume saved for its
application (3 to 90 ms in traces of games), pipewire-pulse shows it with its channels at 0, and a saved 0 looks the
same there. PipeWire itself tells them apart: the node of the stream has no `channelVolumes` until then.

`Restores` holds a stream that comes at 0 back until its volume changes, or until `pw-dump` shows its node with
channel volumes that are all 0: then it is at 0. A restored volume above 0 needs no help, the next snapshot of
pipewire-pulse shows it. Without `pw-dump`, or when it doesn't tell in time, the stream counts as it is after
`FALLBACK`.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import replace
from typing import Any

from xtouch_daemon.audio.model import Stream
from xtouch_daemon.system.commands import end
from xtouch_daemon.system.processes import dies_with_parent
from xtouch_daemon.system.tasks import Tasks

_LOGGER = logging.getLogger(__name__)

COMMAND = "pw-dump"
FALLBACK = 1.0
"""Seconds a new stream at 0 waits at most, when `pw-dump` can't tell whether it is at 0."""
READ_SIZE = 65536

type Spawn = Callable[..., Awaitable[Any]]
"""Starts a process like `asyncio.create_subprocess_exec` (tests give a fake)."""


async def node_volumes(reader: asyncio.StreamReader, node: int, serial: int | None) -> AsyncIterator[tuple[float, ...]]:
    """
    The `channelVolumes` of `node` in the output of `pw-dump -m <node>`, each time it shows them (empty: not set
    yet). Ends when the node is gone, or another one has its id (`serial` differs).
    """
    decoder = json.JSONDecoder()
    buffer = ""
    while chunk := await reader.read(READ_SIZE):
        buffer += chunk.decode(errors="replace")
        while True:
            text = buffer.lstrip()
            try:
                objects, length = decoder.raw_decode(text)
            except ValueError:
                # the rest of the array is still to come
                buffer = text
                break
            buffer = text[length:]
            for item in objects if isinstance(objects, list) else ():
                if item.get("id") != node:
                    continue
                info = item.get("info")
                if info is None:
                    return
                found = (info.get("props") or {}).get("object.serial")
                if serial is not None and found is not None and int(found) != serial:
                    return
                for props in (info.get("params") or {}).get("Props", []):
                    if "channelVolumes" in props:
                        yield tuple(float(value) for value in props["channelVolumes"])
                        break


class Restores:
    """See the module: marks the new streams that wait for their volume (`mark`)."""

    def __init__(self, spawn: Spawn = asyncio.create_subprocess_exec) -> None:
        self._spawn = spawn
        self._seen: set[int] = set()
        """The streams of the last snapshot."""
        self._waiting: dict[int, float] = {}
        """The streams that wait for their volume, with the time they count as they are."""
        self._watches: dict[int, asyncio.Task[None]] = {}
        """The `pw-dump` of each stream that waits, by stream."""
        self._tasks = Tasks()
        self.changed: Callable[[], None] = lambda: None
        """Called when `pw-dump` showed that a stream that waits is at 0: a new snapshot shows it ready."""

    def mark(self, streams: tuple[Stream, ...], now: float) -> tuple[tuple[Stream, ...], float | None]:
        """
        `streams` with `ready` False for the ones that wait, and the seconds until the next of them counts as it is
        (None: none waits).
        """
        present = {stream.index for stream in streams}
        for index in [index for index in self._waiting if index not in present]:
            self._done(index)
        for stream in streams:
            if stream.index not in self._seen and stream.volume == 0 and stream.loudness is None:
                self._waiting[stream.index] = now + FALLBACK
                if stream.node is not None:
                    self._watches[stream.index] = self._tasks.spawn(
                        self._watch(stream.index, stream.node, stream.serial), f"volume of stream {stream.index}"
                    )
        self._seen = present
        for stream in streams:
            due = self._waiting.get(stream.index)
            if due is not None and (stream.volume != 0 or now >= due):
                self._done(stream.index)
        marked = tuple(replace(stream, ready=False) if stream.index in self._waiting else stream for stream in streams)
        return marked, min(self._waiting.values()) - now if self._waiting else None

    def _done(self, index: int) -> None:
        self._waiting.pop(index, None)
        if (task := self._watches.pop(index, None)) is not None:
            task.cancel()

    async def _watch(self, index: int, node: int, serial: int | None) -> None:
        try:
            process = await self._spawn(
                *dies_with_parent([COMMAND, "-m", "--no-colors", str(node)]),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as e:
            _LOGGER.debug(f"Can't follow the volume of stream {index} ({COMMAND}: {e}): it waits {FALLBACK:g} s")
            return
        try:
            assert process.stdout is not None
            async for volumes in node_volumes(process.stdout, node, serial):
                if not volumes:
                    continue
                if max(volumes) == 0 and index in self._waiting:
                    # WirePlumber gave it 0: it is at 0. Not `_done()`, which would cancel this task
                    del self._waiting[index]
                    self._watches.pop(index, None)
                    self.changed()
                return
        finally:
            await end(process)

    async def close(self) -> None:
        """Ends the `pw-dump` of the streams that wait."""
        self._tasks.cancel()
        await self._tasks.wait_closed()
        self._watches.clear()
