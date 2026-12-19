"""
The programs of bindings and custom channels (`set`, `watch`, `poll`, `run`): one that sets a value (or runs for a
button) and ends, one that watches it and prints a line per change, and one that prints it and ends (`output()`). They
run without a shell. The services of Home Assistant
that bindings of entities call go through here too (`call_service()`, with the connection `hass`). The tests use a
`Commands` of their own (`tests/support/commands.py`), the twin one that only watches (`SimulatedCommands`), and reads
entities but calls no services.
"""

import asyncio
import collections
import contextlib
from collections.abc import AsyncIterator, Coroutine, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from xtouch_daemon.homeassistant.client import HomeAssistantError
from xtouch_daemon.system.processes import dies_with_parent
from xtouch_daemon.system.tasks import Tasks

if TYPE_CHECKING:
    from xtouch_daemon.audio.loudness import LoudnessFilters
    from xtouch_daemon.config.bindings import EasyEffectsBinding
    from xtouch_daemon.homeassistant.client import HomeAssistant
    from xtouch_daemon.system.easyeffects import EasyEffects

RUN_TIMEOUT = 10.0
"""Seconds a program that sets a value may take before it is killed."""


class CommandError(Exception):
    """A program could not be started, failed, or took too long."""


class Commands:
    """Runs the programs, and the tasks that own them: `wait_closed()` waits until they ended."""

    simulated = False
    """Whether nothing is set for real (Simulate): values start in the middle, so the preview is not dark."""

    def __init__(self, hass: HomeAssistant | None = None, easyeffects: EasyEffects | None = None) -> None:
        self._tasks = Tasks()
        self.hass = hass
        """The connection to Home Assistant, for the parts bound to its entities; None without one."""
        self.easyeffects = easyeffects
        """The connection to EasyEffects, for the buttons and LEDs of `{ easyeffects = ... }`; None without one."""
        self.loudness: LoudnessFilters | None = None
        """The loudness filters of the channels with `loudness`; None without them (a twin, Simulate)."""
        self.ran: collections.Counter[tuple[str, bool]] = collections.Counter()
        """
        The programs run, for the metrics: by how (`run`, `poll`, `watch`) and whether they did their part (a `watch`
        that started, a `run` or `poll` that ended well in time).
        """

    def start(self, coroutine: Coroutine[Any, Any, None], name: str) -> asyncio.Task[None]:
        """A task that runs programs; it is waited for by `wait_closed()`."""
        return self._tasks.spawn(coroutine, name)

    async def wait_closed(self) -> None:
        await self._tasks.wait_closed()

    async def run(self, argv: Sequence[str]) -> None:
        """Runs a program to its end; CommandError if it can't start, fails, or takes longer than RUN_TIMEOUT."""
        try:
            await _run(argv, RUN_TIMEOUT, output=False)
        except CommandError:
            self.ran["run", False] += 1
            raise
        self.ran["run", True] += 1

    async def output(self, argv: Sequence[str], limit: float) -> str:
        """
        Runs a program to its end and returns what it printed (a `poll`, also in Simulate: it only reads);
        CommandError if it can't start, fails, or takes longer than `limit` seconds.
        """
        try:
            printed = await _run(argv, limit, output=True)
        except CommandError:
            self.ran["poll", False] += 1
            raise
        self.ran["poll", True] += 1
        return printed.decode(errors="replace")

    async def lines(self, argv: Sequence[str]) -> AsyncIterator[str]:
        """The lines a program prints, until it ends; CommandError if it can't start."""
        try:
            # a `watch` runs as long as the daemon: it ends with it, also when the daemon is killed
            process = await asyncio.create_subprocess_exec(
                *dies_with_parent(argv),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as e:
            self.ran["watch", False] += 1
            raise CommandError(f"can't start {argv[0]}: {e.strerror or e}") from e
        self.ran["watch", True] += 1
        assert process.stdout is not None
        try:
            while line := await process.stdout.readline():
                yield line.decode(errors="replace").strip()
        finally:
            await end(process)

    async def call_service(self, service: str, data: Mapping[str, Any] | None, entity_id: str | None) -> None:
        """Calls a service of Home Assistant, on an entity; HomeAssistantError if it can't."""
        if self.hass is None:
            raise HomeAssistantError("no connection to Home Assistant")
        await self.hass.call_service(service, data, entity_id)

    async def press_easyeffects(self, action: EasyEffectsBinding) -> None:
        """Switches EasyEffects as a press does; CommandError if it does not run."""
        if self.easyeffects is None or not await self.easyeffects.press(action):
            raise CommandError("EasyEffects does not run (start it with easyeffects --service-mode)")


class SimulatedCommands(Commands):
    """
    Runs the `watch` and `poll` programs only, never `set` and `run`, calls no services and switches nothing in
    EasyEffects: for the twin, whose controls must not change the machine or the home. It reads the entities of `hass`
    and the state of `easyeffects`, if it has them.
    """

    simulated = True

    async def run(self, argv: Sequence[str]) -> None:
        pass

    async def call_service(self, service: str, data: Mapping[str, Any] | None, entity_id: str | None) -> None:
        pass

    async def press_easyeffects(self, action: EasyEffectsBinding) -> None:
        pass


async def run_program(argv: Sequence[str], limit: float = RUN_TIMEOUT) -> None:
    """Runs a program of the daemon itself to its end; CommandError if it can't start, fails, or takes too long."""
    await _run(argv, limit, output=False)


async def _run(argv: Sequence[str], limit: float, output: bool) -> bytes:
    """Runs a program to its end, and returns what it printed if `output`; see `Commands.run()`."""
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE if output else asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as e:
        raise CommandError(f"can't start {argv[0]}: {e.strerror or e}") from e
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), limit)
    except TimeoutError:
        raise CommandError(f"{argv[0]} took longer than {limit:g} s") from None
    finally:
        await end(process)
    if process.returncode != 0:
        lines = stderr.decode(errors="replace").strip().splitlines()
        raise CommandError(f"{argv[0]} failed ({process.returncode})" + (f": {lines[-1]}" if lines else ""))
    return stdout or b""


async def end(process: asyncio.subprocess.Process) -> None:
    """
    Kills the program if it still runs and waits for it, also when the task is cancelled again meanwhile: otherwise
    the process is never waited for.
    """
    if process.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
    cancelled = False
    while True:
        try:
            await process.wait()
        except asyncio.CancelledError:
            # killed, so the wait is short
            cancelled = True
        else:
            break
    if cancelled:
        raise asyncio.CancelledError
