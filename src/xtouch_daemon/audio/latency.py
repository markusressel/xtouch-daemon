"""
How long the audio of a stream or an output takes to be heard, from PipeWire's latency of its ports: the meters wait
that long, so they light up with what you hear (see `Meter`).

Bluetooth headphones are the reason: an output with AAC takes about 250 ms from its input to the ear. PipeWire puts
that on every port that leads there: the `Latency` param of a port, in the direction `Input`, says how long the audio
takes from that port to the end of the graph (the same number that a browser delays its video by). pipewire-pulse
doesn't pass it on (`pactl` shows 0), so `Latencies` follows the graph with a long-running `pw-dump --monitor`.

Only streams that play and outputs have a latency here: a meter of an input shows what you say, as you say it.
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from xtouch_daemon.audio.pins import Process, Spawn
from xtouch_daemon.system.processes import dies_with_parent

_LOGGER = logging.getLogger(__name__)

COMMAND = "pw-dump"
RESTART_DELAY = 5.0
"""Seconds before `pw-dump --monitor` starts again after it ended (PipeWire restarted)."""
PLAYING_CLASSES = ("Audio/Sink", "Stream/Output/Audio")
"""The media classes of the nodes with a latency: outputs (also the sinks of filters) and the streams that play."""

type Objects = Mapping[int, Mapping[str, Any]]
"""The objects of the graph as `pw-dump` shows them, by id."""


def apply_dump(objects: dict[int, dict[str, Any]], dump: Iterable[Mapping[str, Any]]) -> None:
    """
    Applies an array of `pw-dump` to the objects: a changed object comes whole, a removed one with `info` null.
    Metadata (no `info`) doesn't matter here.
    """
    for item in dump:
        id_ = item.get("id")
        if not isinstance(id_, int):
            continue
        if item.get("info") is None:
            objects.pop(id_, None)
        else:
            objects[id_] = dict(item)


def _downstream(port: Mapping[str, Any]) -> float:
    """Seconds from the port to the end of the graph: the longest `Input` latency of its `Latency` params."""
    params = (port.get("info") or {}).get("params") or {}
    seconds = 0.0
    for latency in params.get("Latency") or ():
        if isinstance(latency, dict) and latency.get("direction") == "Input":
            seconds = max(seconds, float(latency.get("maxNs") or 0) / 1e9)
    return seconds


def latencies_of(objects: Objects) -> dict[str, float]:
    """
    The latency of each output and stream that plays, in seconds, by its node name and by its `object.serial` (the
    index PulseAudio tools show; see `CaptureTarget.node`).
    """
    nodes: dict[int, tuple[str | None, str | None]] = {}
    for id_, item in objects.items():
        if item.get("type") != "PipeWire:Interface:Node":
            continue
        props = (item.get("info") or {}).get("props") or {}
        if props.get("media.class") in PLAYING_CLASSES:
            serial = props.get("object.serial")
            nodes[id_] = (props.get("node.name"), None if serial is None else str(serial))
    by_node: dict[int, float] = {}
    for item in objects.values():
        if item.get("type") != "PipeWire:Interface:Port":
            continue
        node = ((item.get("info") or {}).get("props") or {}).get("node.id")
        if node in nodes:
            by_node[node] = max(by_node.get(node, 0.0), _downstream(item))
    latencies: dict[str, float] = {}
    for node, seconds in by_node.items():
        for key in nodes[node]:
            if key is not None:
                latencies[key] = seconds
    return latencies


class Latencies:
    """See the module: follows the graph (`follow`); `of()` tells the latency of a node."""

    def __init__(self, spawn: Spawn = asyncio.create_subprocess_exec) -> None:
        self._spawn = spawn
        self._latencies: dict[str, float] = {}

    def of(self, node: str | None) -> float:
        """
        Seconds the audio of the node (a node name or the serial of a stream, None for the default output) takes to be
        heard; 0 if unknown (also for the default output, None: the meters name their outputs).
        """
        return 0.0 if node is None else self._latencies.get(node, 0.0)

    async def follow(self, changed: Callable[[], None] = lambda: None) -> None:
        """Follows the graph until cancelled; calls `changed` after each change of a latency."""
        while True:
            try:
                # it runs as long as its parent: it ends with it, also when the parent is killed
                process = await self._spawn(
                    *dies_with_parent([COMMAND, "--monitor", "--no-colors"]),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
            except OSError as e:
                _LOGGER.info(f"No latencies of the outputs ({COMMAND}: {e}): the meters don't wait for Bluetooth")
                return
            try:
                await self._read(process, changed)
            finally:
                if process.returncode is None:
                    process.kill()
                with contextlib.suppress(ProcessLookupError):
                    await process.wait()
                if self._latencies:
                    self._latencies = {}
                    changed()
            await asyncio.sleep(RESTART_DELAY)

    async def _read(self, process: Process, changed: Callable[[], None]) -> None:
        assert process.stdout is not None
        objects: dict[int, dict[str, Any]] = {}
        lines: list[bytes] = []
        while line := await process.stdout.readline():
            lines.append(line)
            # an array ends with a `]` at the start of a line: the objects in it are indented
            if not line.startswith(b"]"):
                continue
            try:
                dump = json.loads(b"".join(lines))
            except ValueError as e:
                _LOGGER.debug(f"{COMMAND}: an array that is no JSON ({e})")
                dump = []
            lines = []
            if isinstance(dump, list):
                apply_dump(objects, dump)
            latencies = latencies_of(objects)
            if latencies != self._latencies:
                self._latencies = latencies
                changed()
