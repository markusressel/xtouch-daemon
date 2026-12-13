"""
What the daemon keeps right in the sound server, whatever happened before: after each snapshot, `plan()` compares the
state with what the daemon runs and lists what to change, and `Reconciler` carries it out. Whatever a crash left
behind, the next snapshot repairs it:

- A node of a loudness filter or a boost whose process is not one the daemon runs: the filter of a daemon that
  ended without its stop (outside systemd, which ends them with the daemon), or a second one of the same name. Its
  `pipewire` ends (SIGTERM), and its nodes with it.
- A hold sink of a profile switch (`PulseBackend.set_card_profile`) whose process ended: it would stay the default,
  and nothing would play. The hold sink of this process is the backend's to clear (it may switch right now).
- A boosted device itself not at 100 %, muted, or the default, or a stream that plays to it past its boost (`audio.
  boost`): the device goes back to 100 % and unmuted, its boost becomes the default and gets the stream.

Another program may want otherwise (pavucontrol, a script that sets the volume of the device itself). `Repairs` makes
sure that the daemon doesn't fight it in a loop: the first repair is at once and logged, a condition that comes back
waits longer each time (`REPAIR_BACKOFF`), and after `NOISY` repairs in a row a warning says once that something
keeps changing it. A node of another process is ended only after `FOREIGN_GRACE`: one of a filter that ends right now
goes by itself.

Adopting the filters of a daemon before (step B of the filters as units of systemd) is the launcher's (`audio.
filters.Launcher`): the processes it adopts are among `Wanted.ours`, so their nodes are no strangers here.
"""

import asyncio
import contextlib
import logging
import math
import os
import signal
from collections.abc import Callable, Collection, Hashable
from dataclasses import dataclass, field
from typing import ClassVar

from xtouch_daemon.audio.backend import AudioBackend, AudioCommandError
from xtouch_daemon.audio.boost import FULL, Key
from xtouch_daemon.audio.model import DISCONNECTED, AudioState, Direction, NodeKind
from xtouch_daemon.system.processes import alive
from xtouch_daemon.system.tasks import Backoff, Tasks

_LOGGER = logging.getLogger(__name__)

FILTER_PROGRAM = "pipewire"
"""The program of a filter: only a node of it is ended."""
FOREIGN_GRACE = 3.0
"""Seconds a node of a process the daemon doesn't run must stay before it is ended."""
REPAIR_BACKOFF = Backoff(first=1.0, longest=60.0)
"""Seconds before a condition that came back after its repair is repaired again: twice as long each time."""
CALM = 60.0
"""Seconds without a condition after its last repair before it counts as new again (logged, repaired at once)."""
NOISY = 3
"""Repairs of one condition in a row after which the log warns that something else keeps changing it."""


@dataclass(frozen=True)
class Wanted:
    """What the daemon runs, for `plan()`."""

    ours: frozenset[int] = frozenset()
    """The processes of the filters the daemon runs."""
    boosts: frozenset[Key] = frozenset()
    """The boosts that took the volume of their device, and that nothing else is done to (`Boosts.settled()`)."""


@dataclass(frozen=True)
class Action:
    """A change `plan()` asks for. `key` is the condition it repairs, the same in every plan while it lasts."""

    grace: ClassVar[float] = 0.0
    """Seconds the condition must last before it is repaired."""

    @property
    def key(self) -> Hashable:
        return self

    async def run(self, backend: AudioBackend, kill: Callable[[int], None]) -> None:
        raise NotImplementedError


@dataclass(frozen=True)
class EndFilter(Action):
    """The `pipewire` of a filter's node that is not of the daemon's filters."""

    grace: ClassVar[float] = FOREIGN_GRACE
    name: str
    pid: int

    async def run(self, backend: AudioBackend, kill: Callable[[int], None]) -> None:
        with contextlib.suppress(ProcessLookupError):
            kill(self.pid)

    def __str__(self) -> str:
        return f"{self.name}: ending the filter of process {self.pid}, which the daemon doesn't run"


@dataclass(frozen=True)
class UnloadHold(Action):
    """A hold sink of a process that ended."""

    module: int
    pid: int

    async def run(self, backend: AudioBackend, kill: Callable[[int], None]) -> None:
        await backend.unload_module(self.module)

    def __str__(self) -> str:
        return f"Unloading the hold sink of a profile switch of process {self.pid}, which ended"


@dataclass(frozen=True)
class HoldFull(Action):
    """A boosted device itself back to 100 %."""

    direction: Direction
    device: str

    async def run(self, backend: AudioBackend, kill: Callable[[int], None]) -> None:
        await backend.set_device_volume(self.direction, self.device, FULL, raw=True)

    def __str__(self) -> str:
        return f"boost of {self.device}: the device itself back to {FULL}%, its boost has the volume"


@dataclass(frozen=True)
class Unmute(Action):
    """A boosted device itself unmuted: its boost has the Mute."""

    direction: Direction
    device: str

    async def run(self, backend: AudioBackend, kill: Callable[[int], None]) -> None:
        await backend.set_device_mute(self.direction, self.device, False, raw=True)

    def __str__(self) -> str:
        return f"boost of {self.device}: the device itself unmuted, its boost has the Mute"


@dataclass(frozen=True)
class BoostDefault(Action):
    """The boost the default instead of its device itself."""

    direction: Direction
    device: str

    async def run(self, backend: AudioBackend, kill: Callable[[int], None]) -> None:
        await backend.set_default(self.direction, self.device)

    def __str__(self) -> str:
        return f"boost of {self.device}: the default instead of the device itself"


@dataclass(frozen=True)
class ToBoost(Action):
    """A stream that plays to (a recording that records) a boosted device itself, moved to its boost."""

    direction: Direction
    device: str
    index: int

    async def run(self, backend: AudioBackend, kill: Callable[[int], None]) -> None:
        # pinned to the device, it stays pinned, to its boost
        if self.direction == Direction.OUTPUT:
            await backend.move_stream(self.index, self.device)
        else:
            await backend.move_capture(self.index, self.device)

    def __str__(self) -> str:
        return f"boost of {self.device}: #{self.index} moves from the device itself to its boost"


def plan(state: AudioState, wanted: Wanted, ended: Collection[int]) -> list[Action]:
    """
    What to change so that the sound server has the daemon's nodes as they should be (see the module). `ended` are
    the processes of hold sinks that ended.
    """
    if not state.connected:
        return []
    actions: list[Action] = []
    for node in state.nodes:
        if node.kind == NodeKind.HOLD:
            if node.pid is not None and node.pid in ended and node.module is not None:
                actions.append(UnloadHold(node.module, node.pid))
        elif node.pid is not None and node.pid not in wanted.ours and node.program == FILTER_PROGRAM:
            actions.append(EndFilter(node.name, node.pid))
    for boost in state.boosts:
        if (boost.direction, boost.device) not in wanted.boosts:
            continue
        if boost.volume != FULL:
            actions.append(HoldFull(boost.direction, boost.device))
        if boost.muted:
            actions.append(Unmute(boost.direction, boost.device))
        if boost.default:
            actions.append(BoostDefault(boost.direction, boost.device))
        actions.extend(ToBoost(boost.direction, boost.device, index) for index in boost.streams)
    return actions


@dataclass
class _Record:
    since: float
    """When the condition came (again)."""
    present: bool = True
    repairs: int = 0
    """Its repairs in a row (see `CALM`)."""
    last: float = -math.inf
    """When it was repaired last."""
    next: float = -math.inf
    """When it may be repaired again."""


@dataclass
class Repairs:
    """Which actions of a plan are due now (see the module): `due()` with the time of the event loop."""

    _records: dict[Hashable, _Record] = field(default_factory=dict)

    def due(self, actions: list[Action], now: float) -> tuple[list[tuple[Action, int]], float | None]:
        """
        The actions to carry out now, each with its repairs in a row (1 for the first), and when the next one that
        waits is due (None for none).
        """
        keys = {action.key for action in actions}
        for key, record in list(self._records.items()):
            if key not in keys:
                record.present = False
                if now - record.last >= CALM:
                    del self._records[key]
        result: list[tuple[Action, int]] = []
        wake: float | None = None
        for action in actions:
            record = self._records.setdefault(action.key, _Record(now))
            if not record.present:
                record.present, record.since = True, now
            if now - record.last >= CALM:
                record.repairs = 0
            ready = max(record.since + action.grace, record.next)
            if now < ready:
                wake = ready if wake is None else min(wake, ready)
                continue
            record.repairs += 1
            record.last = now
            record.next = now + REPAIR_BACKOFF.delay(record.repairs)
            result.append((action, record.repairs))
        return result, wake


def terminate(pid: int) -> None:
    os.kill(pid, signal.SIGTERM)


class Reconciler:
    """
    Plans after each snapshot (`update()`) and carries out what is due through `backend`, one batch at a time; a
    condition that waits for its repair is planned again when it is due. `wanted()` tells what the daemon runs now.
    `alive` and `kill` reach the processes (the tests replace them).
    """

    def __init__(
        self,
        backend: AudioBackend,
        wanted: Callable[[], Wanted],
        alive: Callable[[int], bool] = alive,
        kill: Callable[[int], None] = terminate,
    ) -> None:
        self.backend = backend
        self.wanted = wanted
        self._alive = alive
        self._kill = kill
        self.state: AudioState = DISCONNECTED
        self.repairs = Repairs()
        self._tasks = Tasks()
        self._busy = False
        """Whether a batch runs: the next plan waits for it."""
        self._again = False
        """Whether a plan is due once the batch ends."""
        self._timer: asyncio.TimerHandle | None = None
        self._closed = False

    def update(self, state: AudioState) -> None:
        """A new snapshot: plans, and carries out what is due."""
        self.state = state
        self.poke()

    def poke(self) -> None:
        """Plans again with the last snapshot: what the daemon runs changed (e.g. a boost took the volume)."""
        if self._closed:
            return
        if self._busy:
            self._again = True
            return
        state = self.state
        # the hold sink of this process is the backend's (see `PulseBackend._clear_hold()`)
        ended = {
            node.pid
            for node in state.nodes
            if node.kind == NodeKind.HOLD
            and node.pid is not None
            and node.pid != os.getpid()
            and not self._alive(node.pid)
        }
        loop = asyncio.get_running_loop()
        due, wake = self.repairs.due(plan(state, self.wanted(), ended), loop.time())
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if wake is not None:
            self._timer = loop.call_at(wake, self.poke)
        if due:
            self._busy = True
            self._tasks.spawn(self._carry_out(due), "repairing the sound server")

    async def _carry_out(self, due: list[tuple[Action, int]]) -> None:
        try:
            for action, repairs in due:
                if repairs == 1:
                    _LOGGER.info(str(action))
                elif repairs == NOISY:
                    _LOGGER.warning(
                        f"{action}: something else keeps changing it, it is set back at most every "
                        f"{REPAIR_BACKOFF.delay(repairs):g} s"
                    )
                else:
                    _LOGGER.debug(str(action))
                try:
                    await action.run(self.backend, self._kill)
                except (AudioCommandError, OSError) as e:
                    (_LOGGER.warning if repairs == 1 else _LOGGER.debug)(f"{action}: failed: {e}")
        finally:
            self._busy = False
            if self._again:
                self._again = False
                self.poke()

    async def close(self) -> None:
        """Repairs nothing any more (the filters end and give the devices their volume back), and waits for a batch."""
        self._closed = True
        if self._timer is not None:
            self._timer.cancel()
        await self._tasks.wait_closed()
