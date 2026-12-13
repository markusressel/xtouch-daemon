"""
What the filters of the daemon in PipeWire share: the loudness filters of channels (`audio.loudness`) and the boosts
of sound devices (`audio.boost`). Each filter is a `pipewire -c <file>` of its own, with a filter-chain in its
configuration; `Filters` runs them, and the two modules add their graphs and what they do with the streams.

A filter runs as a component of the supervisor (`system.tasks.Supervisor`), named like "loudness filter of browser":
one that ends, or whose program can't start (an `OSError`), starts again after `BACKOFF`, longer each time in a row,
and its health is in the status line, the live view and the metrics like that of every other part. When the sound
server comes back after it was lost, every filter starts again at once: a filter keeps running when PipeWire
restarts, but its nodes went with the old PipeWire.

At its end a filter first gives its streams back (`_release()`, a sink that goes away under a stream pauses a
browser, a stream that moves does not), waits until they left it, and only then ends.

A `Launcher` starts the program: today a child process of the daemon (`ChildLauncher`). Another launcher can run it
elsewhere, e.g. as a unit of systemd that outlives the daemon, without a change here.
"""

import abc
import asyncio
import contextlib
import logging
from collections.abc import Callable, Coroutine, Iterable
from pathlib import Path
from typing import Any, Protocol

from xtouch_daemon.audio.backend import AudioBackend
from xtouch_daemon.audio.model import DISCONNECTED, AudioState
from xtouch_daemon.system.commands import end
from xtouch_daemon.system.processes import PROC
from xtouch_daemon.system.tasks import Backoff, Supervisor, Tasks, spawn

_LOGGER = logging.getLogger(__name__)

BACKOFF = Backoff(first=2.0, longest=60.0)
"""Seconds before a filter that ended, or could not start, starts again: twice as long each time in a row."""
LEAVE_TIMEOUT = 2.0
"""Seconds a filter waits at its end for its streams to leave it."""
LEAVE_SETTLE = 0.5
"""Seconds a filter waits after its streams left it, before it ends: PipeWire links them anew meanwhile."""
SET_TIMEOUT = 5.0
"""Seconds `pw-cli` may take to set controls of a filter."""


class Running(Protocol):
    """A filter's program that runs."""

    @property
    def pid(self) -> int:
        """Its process: the one the sound server tells for the filter's nodes."""
        ...

    async def wait(self) -> int | None:
        """Waits until it ended; its exit code."""
        ...

    def terminate(self) -> None:
        """Asks it to end (it starts again, see `Filters.update()`)."""
        ...

    async def end(self) -> None:
        """Ends it if it still runs, and waits for it."""
        ...


class Launcher(Protocol):
    async def start(self, name: str, config: Path) -> Running:
        """
        Starts the program of the filter `name` (its component, e.g. "boost of speaker") with the configuration file
        `config`. Raises OSError when it can't.
        """
        ...

    def config_of(self, pid: int) -> Path | None:
        """
        The configuration file of the process `pid` if it is a filter this launcher starts (also one of a daemon
        before), None for any other process: `audio.reconcile` ends only such a filter.
        """
        ...


class ChildProcess:
    """A filter's `pipewire` as a child process of the daemon."""

    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process

    @property
    def pid(self) -> int:
        return self.process.pid

    async def wait(self) -> int | None:
        return await self.process.wait()

    def terminate(self) -> None:
        with contextlib.suppress(ProcessLookupError):
            self.process.terminate()

    async def end(self) -> None:
        await end(self.process)


class ChildLauncher:
    """Runs each filter as a child process of the daemon: systemd ends it with the daemon's unit."""

    def __init__(self, program: str = "pipewire", proc: Path = PROC) -> None:
        self.program = program
        self.proc = proc

    async def start(self, name: str, config: Path) -> ChildProcess:
        process = await asyncio.create_subprocess_exec(
            self.program,
            "-c",
            str(config),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        return ChildProcess(process)

    def config_of(self, pid: int) -> Path | None:
        """The `<file>` of a `pipewire -c <file>` (the program it runs, by its name), from its command line."""
        try:
            arguments = (self.proc / str(pid) / "cmdline").read_bytes().split(b"\0")
        except OSError:
            return None
        if len(arguments) < 3 or arguments[1] != b"-c":
            return None
        if Path(arguments[0].decode(errors="replace")).name != Path(self.program).name:
            return None
        return Path(arguments[2].decode(errors="replace"))


class FilterEnded(Exception):
    """A filter's program ended by itself: it starts again after the backoff."""


class Filters[K](abc.ABC):
    """
    The filters of one kind, by key (a channel, a device), each a program with its configuration in `directory`.
    `update()` tells them the state of the sound server, `close()` ends them all, their streams given back first.
    """

    def __init__(
        self,
        directory: Path,
        backend: AudioBackend,
        *,
        pipewire: str = "pipewire",
        pw_cli: str = "pw-cli",
        installed: Callable[[], bool],
        supervisor: Supervisor | None = None,
        launcher: Launcher | None = None,
    ) -> None:
        self.directory = directory
        self.backend = backend
        self.pw_cli = pw_cli
        self._installed = installed
        self.supervisor = supervisor if supervisor is not None else Supervisor()
        """Runs each filter as a component (see the module)."""
        self.launcher: Launcher = launcher if launcher is not None else ChildLauncher(pipewire)
        self.state: AudioState = DISCONNECTED
        """The state of the sound server, as `update()` told it last."""
        self._running: dict[K, asyncio.Task[None]] = {}
        """The filters the daemon runs, with the task of their component."""
        self._processes: dict[K, Running] = {}
        """The program of each filter that runs right now."""
        self._ends: dict[K, asyncio.Task[None]] = {}
        """The ends that run, by filter: the filter starts again only after its end (`_launch()`)."""
        self._restarting: set[K] = set()
        """The filters ended to start again at once, with the sound server that came back."""
        self._tasks = Tasks()
        self._warned = False
        self._lost = False
        """Whether the sound server was lost since the daemon was connected to it."""
        self._closing = False
        """Whether `close()` began: nothing starts any more (a command of Home Assistant, a new state)."""

    # -- what a kind of filter tells ------------------------------------------------------------------------------

    @abc.abstractmethod
    def _name(self, key: K) -> str:
        """The filter in the log, e.g. "loudness of browser"."""

    @abc.abstractmethod
    def _component(self, key: K) -> str:
        """The name of its component, e.g. "loudness filter of browser"."""

    @abc.abstractmethod
    def _path(self, key: K) -> Path:
        """The file of its configuration."""

    @abc.abstractmethod
    def _is_file(self, name: str) -> bool:
        """Whether a file name is one of `_path()`'s."""

    @abc.abstractmethod
    def _config(self, key: K) -> str:
        """Its configuration, as it is wanted now."""

    @abc.abstractmethod
    async def _release(self, key: K) -> bool:
        """Gives its streams back before it ends; whether it moved any."""

    @abc.abstractmethod
    def _occupied(self, key: K) -> bool:
        """Whether the sound server tells of streams that still play to it (record it)."""

    def _ending(self, key: K) -> None:  # noqa: B027 (a hook, nothing by default)
        """Its end began: it runs no more (before its streams are given back)."""

    def _ended(self, key: K) -> None:  # noqa: B027 (a hook, nothing by default)
        """It ended."""

    # -- running them -----------------------------------------------------------------------------------------------

    def update(self, state: AudioState) -> None:
        if self.state.connected and not state.connected:
            self._lost = True
        elif state.connected and self._lost:
            # a new PipeWire: the filters still run, but their nodes were the old one's
            self._lost = False
            for key, process in self._processes.items():
                _LOGGER.info(f"{self._name(key)}: the sound server is back, the filter starts again")
                self._restarting.add(key)
                process.terminate()
        self.state = state

    def is_running(self, key: K) -> bool:
        """Whether the daemon runs the filter (its nodes may not be there yet)."""
        return key in self._running

    def pids(self) -> frozenset[int]:
        """The processes of the filters that run right now (see `audio.reconcile`)."""
        return frozenset(process.pid for process in self._processes.values())

    def owns(self, pid: int) -> bool:
        """
        Whether the process `pid` is a filter of this kind with its configuration in this daemon's `directory`: of
        this daemon or one before, never of another daemon (another runtime directory) or another program.
        """
        config = self.launcher.config_of(pid)
        return config is not None and config.parent == self.directory and self._is_file(config.name)

    def _usable(self, keys: Iterable[K], warning: Callable[[], str]) -> bool:
        """Whether the plugin is there for filters `keys` wants; without it a warning (`warning()`) says so once."""
        keys = list(keys)
        if not keys or self._installed():
            return True
        if not self._warned:
            _LOGGER.warning(warning())
            self._warned = True
        return False

    def _launch(self, key: K) -> None:
        """
        Runs the filter, as a component of the supervisor; after its end, if one runs (off and on again quickly): two
        programs of one name would share their nodes' name, and the end would take the new one's state with it.
        """
        ending = self._ends.get(key)
        if ending is None:
            self._running[key] = self._supervise(key)
        else:
            self._running[key] = spawn(self._after(ending, key), f"start the {self._component(key)} after its end")

    def _supervise(self, key: K) -> asyncio.Task[None]:
        return self.supervisor.supervise(self._component(key), lambda: self._run(key), backoff=BACKOFF)

    async def _after(self, ending: asyncio.Task[None], key: K) -> None:
        await asyncio.wait([ending])
        task = self._supervise(key)
        try:
            await task
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    def _write(self, key: K) -> Path:
        """Writes the configuration of the filter as it is wanted now, for its next start."""
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self._config(key))
        return path

    async def _run(self, key: K) -> None:
        """
        Runs the filter's program until it ends, again at once after the sound server came back; raises when it ended
        by itself, or could not start (OSError): the supervisor starts it again after the backoff.
        """
        while True:
            path = self._write(key)
            process = await self.launcher.start(self._component(key), path)
            self._processes[key] = process
            try:
                code = await process.wait()
            finally:
                if self._processes.get(key) is process:
                    del self._processes[key]
                await process.end()
            if key in self._restarting:
                self._restarting.discard(key)
                continue
            raise FilterEnded(f"the filter ended ({code})")

    def _stop(self, key: K) -> None:
        """Ends the filter, after its streams were given back; it runs no more from now on."""
        task = self._running.pop(key, None)
        if task is None:
            return
        # e.g. the strip stops moving streams into it while they move out
        self._ending(key)
        ending = self._tasks.spawn(self._end(key, task), f"end the {self._component(key)}")
        self._ends[key] = ending

        def done(_: asyncio.Task[None]) -> None:
            if self._ends.get(key) is ending:
                del self._ends[key]

        ending.add_done_callback(done)

    async def _end(self, key: K, task: asyncio.Task[None]) -> None:
        try:
            if await self._release(key):
                await self._left(key)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            self._restarting.discard(key)
            with contextlib.suppress(OSError):
                self._path(key).unlink()
            self._ended(key)

    async def _left(self, key: K) -> None:
        """
        Waits until the sound server tells that nothing plays to (records) the filter any more, and then a moment for
        PipeWire to link them anew (at most `LEAVE_TIMEOUT`): a filter ended before that still pauses a browser.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + LEAVE_TIMEOUT
        while self._occupied(key):
            if loop.time() >= deadline:
                return
            await asyncio.sleep(0.05)
        await asyncio.sleep(LEAVE_SETTLE)

    async def _set_params(self, key: K, node: str, pairs: str) -> None:
        """Sets controls of the running filter (`"name" value` pairs) on its node, by `pw-cli`."""
        try:
            process = await asyncio.create_subprocess_exec(
                self.pw_cli,
                "set-param",
                node,
                "Props",
                f"{{ params = [ {pairs} ] }}",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as e:
            _LOGGER.warning(f"{self._name(key)}: can't start {self.pw_cli}: {e.strerror or e}")
            return
        try:
            code = await asyncio.wait_for(process.wait(), SET_TIMEOUT)
        except TimeoutError:
            code = None
        finally:
            await end(process)
        if code != 0:
            _LOGGER.warning(f"{self._name(key)}: {self.pw_cli} could not set the filter ({code})")

    def _start(self, coroutine: Coroutine[Any, Any, None], name: str) -> None:
        if self._closing:
            # it would run past `close()`, unwaited
            coroutine.close()
            return
        self._tasks.spawn(coroutine, name)

    async def close(self) -> None:
        """Ends every filter, each after its streams were given back."""
        self._closing = True
        for key in list(self._running):
            self._stop(key)
        await self._tasks.wait_closed()
