"""
Which streams are pinned to an output (or recordings to an input) and which follow the default, read and written in
PipeWire's `default` metadata with `pw-metadata`.

A stream follows the default output unless its node has the keys `target.object` (the `object.serial` of the output)
and `target.node` (its node id) in that metadata, of the type `Spa:Id`; -1 or no key means it follows the default.
WirePlumber moves a stream when its keys change, so writing them is how a stream moves for good. A move with
`pactl move-sink-input` pins too, except a move to the current default output: that sets -1, the stream follows the
default from then on.

`Pins` follows the metadata (a long-running `pw-metadata -m -n default`) and writes it. `PinningBackend` is a
`PulseBackend` whose moves pin, with `pinned` filled in on the streams and recordings of its states. Without
`pw-metadata` (not installed, or no PipeWire) the pins are unknown (`None`) and a move is a plain move.
"""

import asyncio
import contextlib
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Protocol

import pulsectl_asyncio

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.model import DISCONNECTED, AudioState, Direction
from xtouch_daemon.audio.pulse import CLIENT_NAME, PulseBackend, PulseFactory
from xtouch_daemon.system.processes import dies_with_parent

_LOGGER = logging.getLogger(__name__)

METADATA = "default"
COMMAND = "pw-metadata"
KEYS = ("target.object", "target.node")
"""The keys of a pin: the serial of the target, and its node id."""
FOLLOW = "-1"
"""The value of a key of a stream that follows the default."""
TYPE = "Spa:Id"
RESTART_DELAY = 5.0
"""Seconds before `pw-metadata -m` starts again after it ended (PipeWire restarted)."""

_UPDATE = re.compile(r"^update: id:(\d+) key:'(.*?)' value:'(.*)' type:'(.*?)'$")


@dataclass(frozen=True)
class Update:
    """A line of `pw-metadata`: a key of a subject (a node id) changed; `value` None: the key went."""

    subject: int
    key: str | None
    """None: every key of the subject went."""
    value: str | None


def parse_update(line: str) -> Update | None:
    """
    A line of `pw-metadata`, e.g. `update: id:216 key:'target.object' value:'19989' type:'Spa:Id'`; None for the
    others.
    """
    match = _UPDATE.match(line.strip())
    if match is None:
        return None
    subject, key, value, _ = match.groups()
    return Update(int(subject), None if key == "(null)" else key, None if value == "(null)" else value)


def apply_update(keys: dict[int, dict[str, str]], update: Update) -> None:
    """Applies a line to the keys of a pin of each subject (`KEYS` only)."""
    if update.key is None:
        keys.pop(update.subject, None)
        return
    if update.key not in KEYS:
        return
    of = keys.setdefault(update.subject, {})
    if update.value is None:
        of.pop(update.key, None)
    else:
        of[update.key] = update.value
    if not of:
        del keys[update.subject]


def pinned_nodes(keys: Mapping[int, Mapping[str, str]]) -> frozenset[int]:
    """The subjects with a pin: a key with another value than -1."""
    return frozenset(subject for subject, of in keys.items() if any(value != FOLLOW for value in of.values()))


def with_pins(state: AudioState, pinned: frozenset[int] | None) -> AudioState:
    """The state with `pinned` of each stream and recording: None for all while the pins are unknown."""
    if not state.connected:
        return state

    def pin(node: int | None) -> bool | None:
        return None if pinned is None else node is not None and node in pinned

    return replace(
        state,
        streams=tuple(replace(stream, pinned=pin(stream.node)) for stream in state.streams),
        captures=tuple(replace(capture, pinned=pin(capture.node)) for capture in state.captures),
    )


class Process(Protocol):
    stdout: asyncio.StreamReader | None
    returncode: int | None

    async def wait(self) -> int: ...
    def kill(self) -> None: ...


type Spawn = Callable[..., Awaitable[Any]]
"""Starts a process like `asyncio.create_subprocess_exec` (tests give a fake)."""


class Pins:
    """See the module: follows the pins (`follow`), and writes them (`pin`, `unpin`)."""

    def __init__(self, spawn: Spawn = asyncio.create_subprocess_exec) -> None:
        self._spawn = spawn
        self._keys: dict[int, dict[str, str]] = {}
        self.available = False
        """Whether `pw-metadata` follows the metadata now: the pins are known."""

    @property
    def pinned(self) -> frozenset[int] | None:
        """The nodes pinned to a target; None while the pins are unknown."""
        return pinned_nodes(self._keys) if self.available else None

    async def follow(self, changed: Callable[[], None]) -> None:
        """Follows the metadata until cancelled; calls `changed` after each change of `pinned`."""
        while True:
            try:
                # it runs as long as its parent: it ends with it, also when the parent is killed
                process = await self._spawn(
                    *dies_with_parent([COMMAND, "-m", "-n", METADATA]),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
            except OSError as e:
                _LOGGER.info(f"No pins of streams ({COMMAND}: {e}): a move of a stream is a plain move")
                return
            try:
                await self._read(process, changed)
            finally:
                if process.returncode is None:
                    process.kill()
                with contextlib.suppress(ProcessLookupError):
                    await process.wait()
                if self.available:
                    self.available = False
                    self._keys.clear()
                    changed()
            await asyncio.sleep(RESTART_DELAY)

    async def _read(self, process: Process, changed: Callable[[], None]) -> None:
        assert process.stdout is not None
        while line := (await process.stdout.readline()).decode(errors="replace"):
            before = self.pinned
            if line.startswith("Found"):
                # the metadata is there: what follows are its keys
                self.available = True
            update = parse_update(line)
            if update is not None:
                apply_update(self._keys, update)
            if self.pinned != before:
                changed()

    async def pin(self, subject: int, serial: int, node: int) -> None:
        """Pins the stream or recording of the node `subject` to the output or input of `serial` and `node`."""
        await self._set(subject, str(serial), str(node))

    async def unpin(self, subject: int) -> None:
        """Lets the stream or recording of the node `subject` follow the default."""
        await self._set(subject, FOLLOW, FOLLOW)

    async def _set(self, subject: int, serial: str, node: str) -> None:
        for key, value in zip(KEYS, (serial, node), strict=True):
            try:
                process = await self._spawn(
                    COMMAND,
                    "-n",
                    METADATA,
                    str(subject),
                    key,
                    value,
                    TYPE,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
            except OSError as e:
                raise AudioCommandError(f"{COMMAND} can't run: {e}") from e
            if await process.wait() != 0:
                raise AudioCommandError(f"{COMMAND} failed to set {key} of node {subject}")


class PinningBackend(PulseBackend):
    """
    A `PulseBackend` whose moves pin (`move_stream`, `move_capture`, also to the default), which lets a stream or a
    recording follow the default again (`follow_default_stream`, `follow_default_capture`), and whose states say what
    is pinned (`Stream.pinned`). Without pins (see the module) a move is a plain move.
    """

    def __init__(
        self,
        pulse_factory: PulseFactory = pulsectl_asyncio.PulseAsync,
        client_name: str = CLIENT_NAME,
        pins: Pins | None = None,
    ) -> None:
        super().__init__(pulse_factory, client_name)
        self.pins = pins or Pins()
        self._state: AudioState = DISCONNECTED
        self._on_state: Callable[[AudioState], None] = lambda state: None

    async def run(self, on_state: Callable[[AudioState], None]) -> None:
        self._on_state = on_state
        following = asyncio.create_task(self.pins.follow(self._tell))
        try:
            await super().run(self._came)
        finally:
            following.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await following

    def _came(self, state: AudioState) -> None:
        self._state = state
        self._tell()

    def _tell(self) -> None:
        self._on_state(with_pins(self._state, self.pins.pinned))

    async def move_stream(self, index: int, sink: str, *, raw: bool = False) -> None:
        stream = self._state.stream(index)
        # a pin names the node of the output, which is the sink of its boost (see `audio.boost`)
        if raw or not await self._pin(stream.node if stream is not None else None, Direction.OUTPUT, sink):
            await super().move_stream(index, sink, raw=raw)

    async def move_capture(self, index: int, source: str, *, raw: bool = False) -> None:
        capture = next((each for each in self._state.captures if each.index == index), None)
        if raw or not await self._pin(capture.node if capture is not None else None, Direction.INPUT, source):
            await super().move_capture(index, source, raw=raw)

    async def _pin(self, subject: int | None, direction: Direction, name: str) -> bool:
        """Pins `subject` to the device `name`; False when it can't (no pins, ids unknown): then a move does it."""
        device = self._state.device(direction, name)
        if not self.pins.available or subject is None or device is None or device.serial is None or device.node is None:
            return False
        await self.pins.pin(subject, device.serial, device.node)
        return True

    async def follow_default_stream(self, index: int) -> None:
        stream = self._state.stream(index)
        await self._unpin(stream.node if stream is not None else None, f"stream #{index}")

    async def follow_default_capture(self, index: int) -> None:
        capture = next((each for each in self._state.captures if each.index == index), None)
        await self._unpin(capture.node if capture is not None else None, f"recording #{index}")

    async def _unpin(self, subject: int | None, what: str) -> None:
        if not self.pins.available:
            raise AudioCommandError(f"{what} can't follow the default: no {COMMAND}")
        if subject is None:
            raise AudioCommandError(f"{what} is gone")
        await self.pins.unpin(subject)
