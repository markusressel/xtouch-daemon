"""
What the filters of the daemon in PipeWire share: the loudness filters of channels (`audio.loudness`) and the boosts
of sound devices (`audio.boost`). Each filter is a `pipewire -c <file>` of its own, with a filter-chain in its
configuration; `Filters` runs them, and the two modules add their graphs and what they do with the streams.

A filter runs as a component of the supervisor (`system.tasks.Supervisor`), named like "loudness filter of browser":
one that ends, or whose program can't start (an `OSError`), starts again after `BACKOFF`, longer each time in a row,
and its health is in the status line, the live view and the metrics like that of every other part. When the sound
server comes back after it was lost, every filter starts again at once: a filter keeps running when PipeWire
restarts, but its nodes went with the old PipeWire. A filter whose program runs but whose nodes are gone (its
filter-chain unloaded itself) starts again after `NODE_GRACE`.

At its end a filter first gives its streams back (`_release()`, a sink that goes away under a stream pauses a
browser, a stream that moves does not), waits until they left it, and only then ends.

A filter outlives the daemon when the daemon crashes, so the sound plays on while it starts again. A `Launcher`
starts the program out of the daemon's reach (`launcher()` picks one): with a user manager of systemd in a scope unit
of its own (`SystemdLauncher`: systemd ends the whole cgroup of the daemon's service when it stops or crashes, a child
process with it), else as a process in a session of its own (`ChildLauncher`). The next daemon adopts it
(`_adopt()`): a node of the filter's name whose process (`pipewire.sec.pid`) runs `pipewire -c` with the filter's
file, if the file holds what the daemon would write now. A filter with another configuration is not adopted: the new
one starts, and `audio.reconcile` moves the streams to it and ends the old one.

An orderly stop (`close()`) ends the filters, also for a restart: systemd tells the daemon nothing of a start that
follows its stop. A stop because an essential part failed (`close(keep=True)`: systemd starts the daemon again)
leaves them running for the next daemon.
"""

import abc
import asyncio
import contextlib
import hashlib
import logging
import os
import re
import shutil
import signal
import subprocess
from collections.abc import Callable, Coroutine, Iterable, Mapping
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
ADOPT_WAIT = 5.0
"""
Seconds the first start of a filter waits for the sound server when a daemon before left its file: the filter of
that daemon may still run, to be adopted.
"""
NODE_GRACE = 5.0
"""Seconds a filter's program may run without a node in the sound server before it starts again."""
STOP_TIMEOUT = 5.0
"""Seconds `systemctl` may take to stop the scope unit of a filter left from before."""
UNIT_PREFIX = "xtouch-filter-"
"""The start of the names of the scope units of the filters (`SystemdLauncher`)."""


class Running(Protocol):
    """A filter's program that runs."""

    @property
    def pid(self) -> int:
        """Its process: the one the sound server tells for the filter's nodes."""
        ...

    async def wait(self) -> int | None:
        """Waits until it ended; its exit code, None if unknown (not a child of the daemon)."""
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

    def adopt(self, pid: int, config: Path) -> Running | None:
        """The program of the process `pid` if it is a filter with the file `config` (`config_of()`), else None."""
        ...


class FilterProcess:
    """
    A filter's program, waited for by its pidfd: a child of the daemon (`popen`), or one that a daemon before started
    (not a child: its parent waits for it, the user manager of systemd after that daemon's end).
    """

    def __init__(self, pid: int, pidfd: int, popen: subprocess.Popen[bytes] | None = None) -> None:
        self._pid = pid
        self._fd = pidfd
        self._popen = popen
        self._exited = False

    @property
    def pid(self) -> int:
        return self._pid

    async def wait(self) -> int | None:
        if not self._exited:
            loop = asyncio.get_running_loop()
            exited = loop.create_future()
            loop.add_reader(self._fd, lambda: exited.done() or exited.set_result(None))
            try:
                await exited
            finally:
                loop.remove_reader(self._fd)
            self._exited = True
        # it ended: the wait for a child is no wait
        return self._popen.wait() if self._popen is not None else None

    def _signal(self, signum: int) -> None:
        if not self._exited and self._fd >= 0:
            with contextlib.suppress(ProcessLookupError):
                signal.pidfd_send_signal(self._fd, signum)

    def terminate(self) -> None:
        self._signal(signal.SIGTERM)

    async def end(self) -> None:
        """Kills it if it still runs and waits for it, also when the task is cancelled again meanwhile."""
        self._signal(signal.SIGKILL)
        cancelled = False
        while True:
            try:
                await self.wait()
            except asyncio.CancelledError:
                # killed, so the wait is short
                cancelled = True
            else:
                break
        self.close()
        if cancelled:
            raise asyncio.CancelledError

    def close(self) -> None:
        """Lets go of the process without ending it."""
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1


class ChildLauncher:
    """
    Runs each filter as a process of the daemon in a session of its own: it outlives the daemon, also a Ctrl+C in the
    terminal, but not the end of the daemon's unit of systemd, which ends its whole cgroup (see `SystemdLauncher`).
    """

    def __init__(self, program: str = "pipewire", proc: Path = PROC) -> None:
        self.program = program
        self.proc = proc

    def _argv(self, name: str, config: Path) -> list[str]:
        return [self.program, "-c", str(config)]

    async def start(self, name: str, config: Path) -> FilterProcess:
        # not asyncio's: its transport kills the process when it is closed or collected, the end of the daemon too
        popen = subprocess.Popen(  # noqa: ASYNC220 (a fork and exec, as asyncio's does too)
            self._argv(name, config),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return FilterProcess(popen.pid, os.pidfd_open(popen.pid), popen)

    def adopt(self, pid: int, config: Path) -> FilterProcess | None:
        try:
            process = FilterProcess(pid, os.pidfd_open(pid))
        except OSError:
            return None
        # checked once the pidfd is open: the id of a process that ended before could be another's now
        if self.config_of(pid) != config:
            process.close()
            return None
        return process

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


def unit_name(config: Path) -> str:
    """
    The scope unit of the filter with the file `config`, e.g. `xtouch-filter-loudness-browser-1a2b3c4d.scope`: with a
    hash of the file's path and what it holds, so a filter with another configuration gets another unit.
    """
    digest = hashlib.sha256(str(config).encode() + b"\0" + config.read_bytes()).hexdigest()[:8]
    return f"{UNIT_PREFIX}{re.sub(r'[^A-Za-z0-9_.-]', '_', config.stem)}-{digest}.scope"


class SystemdLauncher(ChildLauncher):
    """
    Runs each filter in a scope unit of its own of the user manager of systemd (`systemd-run --user --scope`): out of
    the cgroup of the daemon's service, which systemd ends when the daemon stops or crashes. The program is still a
    child of the daemon (`systemd-run` becomes it). The unit stops with PipeWire (`PartOf=`): the filter's nodes are
    gone then anyway. Starting it again is the daemon's, not systemd's.
    """

    def __init__(
        self,
        program: str = "pipewire",
        proc: Path = PROC,
        *,
        runtime: Path,
        systemd_run: str = "systemd-run",
        systemctl: str = "systemctl",
    ) -> None:
        super().__init__(program, proc)
        self.runtime = runtime
        """The runtime directory of the user: the user manager keeps its transient units in it."""
        self.systemd_run = systemd_run
        self.systemctl = systemctl

    def _argv(self, name: str, config: Path) -> list[str]:
        return [
            self.systemd_run,
            "--user",
            "--scope",
            "--quiet",
            "--collect",
            f"--unit={unit_name(config)}",
            f"--description=xtouch-daemon: {name}",
            "--property=PartOf=pipewire.service",
            "--property=After=pipewire.service",
            "--",
            *super()._argv(name, config),
        ]

    async def start(self, name: str, config: Path) -> FilterProcess:
        unit = unit_name(config)
        if (self.runtime / "systemd" / "transient" / unit).exists():
            # left from before (without its nodes, else it was adopted) or still going away: it holds the name
            await self._stop(unit)
        return await super().start(name, config)

    async def _stop(self, unit: str) -> None:
        try:
            process = await asyncio.create_subprocess_exec(
                self.systemctl,
                "--user",
                "stop",
                unit,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as e:
            _LOGGER.warning(f"Can't stop {unit}: {e.strerror or e}")
            return
        try:
            await asyncio.wait_for(process.wait(), STOP_TIMEOUT)
        except TimeoutError:
            _LOGGER.warning(f"Stopping {unit} took longer than {STOP_TIMEOUT:g} s")
        finally:
            await end(process)


def launcher(
    program: str = "pipewire",
    environ: Mapping[str, str] = os.environ,
    which: Callable[[str], str | None] = shutil.which,
) -> Launcher:
    """
    The launcher of the filters on this machine: `SystemdLauncher` while a user manager of systemd runs (its socket in
    the runtime directory) and `systemd-run` is there, also for a daemon started in a terminal; else `ChildLauncher`.
    """
    runtime = environ.get("XDG_RUNTIME_DIR")
    if runtime and (Path(runtime) / "systemd" / "private").exists() and which("systemd-run") is not None:
        return SystemdLauncher(program, runtime=Path(runtime))
    return ChildLauncher(program)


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
        self._fresh: set[K] = set()
        """The filters launched whose first program is not decided yet: adopted, or started (`_adopt()`)."""
        self._awaiting: dict[K, asyncio.Future[Running | None]] = {}
        """The filters whose adoption waits for the sound server, see `ADOPT_WAIT`."""
        self._missing: dict[K, float] = {}
        """Since when the sound server has no node of each filter's program (from its start), while it has none."""
        self._node_timer: asyncio.TimerHandle | None = None
        self._tasks = Tasks()
        self._warned = False
        self._lost = False
        """Whether the sound server was lost since the daemon was connected to it."""
        self._closing = False
        """Whether `close()` began: nothing starts any more (a command of Home Assistant, a new state)."""
        self._keeping = False
        """Whether `close()` leaves the programs running, for the next daemon."""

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
    def _node_name(self, key: K) -> str:
        """The node name of its sink or source."""

    @abc.abstractmethod
    def _config(self, key: K) -> str:
        """Its configuration, as it is wanted now."""

    @abc.abstractmethod
    async def _release(self, key: K) -> bool:
        """Gives its streams back before it ends; whether it moved any."""

    @abc.abstractmethod
    def _occupied(self, key: K) -> bool:
        """Whether the sound server tells of streams that still play to it (record it)."""

    def _adopted(self, key: K) -> None:  # noqa: B027 (a hook, nothing by default)
        """Its program of a daemon before was adopted: it runs, as it is wanted now."""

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
        if state.connected and not self.state.connected:
            # their nodes come with the new connection
            now = asyncio.get_running_loop().time()
            self._missing = dict.fromkeys(self._missing, now)
        self.state = state
        if state.connected:
            for key, waiting in list(self._awaiting.items()):
                if not waiting.done():
                    waiting.set_result(self._adoptable(key))
        self._watch_nodes()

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
        self._fresh.add(key)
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

    async def _adopt(self, key: K) -> Running | None:
        """
        The program of the filter that a daemon before left running, if its file holds what is wanted now and the
        sound server has a node of its name of that program (waiting up to `ADOPT_WAIT` for the sound server). None
        without one: no file (the daemon before ended it), another configuration, or no node.
        """
        try:
            written = self._path(key).read_text()
        except OSError:
            return None
        if written != self._config(key):
            return None
        if self.state.connected:
            return self._adoptable(key)
        waiting: asyncio.Future[Running | None] = asyncio.get_running_loop().create_future()
        self._awaiting[key] = waiting
        try:
            return await asyncio.wait_for(waiting, ADOPT_WAIT)
        except TimeoutError:
            return None
        except asyncio.CancelledError:
            # ended right after the snapshot that adopted it: it ends too, unless it is kept
            if waiting.done() and not waiting.cancelled() and (adopted := waiting.result()) is not None:
                if self._processes.get(key) is adopted:
                    del self._processes[key]
                if not self._keeping:
                    await adopted.end()
            raise
        finally:
            self._awaiting.pop(key, None)

    def _adoptable(self, key: K) -> Running | None:
        """
        The program of a node of the filter's name in the sound server that the daemon doesn't run, running with the
        filter's file (the newest node first); it is among `pids()` from now on.
        """
        ours = self.pids()
        name = self._node_name(key)
        for node in sorted(self.state.nodes, key=lambda node: node.index, reverse=True):
            if node.name != name or node.pid is None or node.pid in ours:
                continue
            process = self.launcher.adopt(node.pid, self._path(key))
            if process is not None:
                _LOGGER.info(f"{self._name(key)}: adopting the filter that runs since before (process {node.pid})")
                self._processes[key] = process
                return process
        return None

    async def _run(self, key: K) -> None:
        """
        Runs the filter's program until it ends, again at once after the sound server came back; raises when it ended
        by itself, or could not start (OSError): the supervisor starts it again after the backoff. Its first program
        may be one a daemon before left running (`_adopt()`).
        """
        loop = asyncio.get_running_loop()
        while True:
            process = await self._adopt(key) if key in self._fresh else None
            self._fresh.discard(key)
            if process is not None:
                self._processes[key] = process
                self._adopted(key)
            else:
                path = self._write(key)
                process = await self.launcher.start(self._component(key), path)
                self._processes[key] = process
            self._missing[key] = loop.time()
            try:
                code = await process.wait()
            finally:
                if self._processes.get(key) is process:
                    del self._processes[key]
                    self._missing.pop(key, None)
                if self._keeping and isinstance(process, FilterProcess):
                    process.close()
                elif not self._keeping:
                    await process.end()
            if key in self._restarting:
                self._restarting.discard(key)
                continue
            raise FilterEnded(f"the filter ended ({code})")

    def _watch_nodes(self) -> None:
        """Starts a filter again whose program runs without a node for `NODE_GRACE` (checked again when due)."""
        if self._node_timer is not None:
            self._node_timer.cancel()
            self._node_timer = None
        if not self.state.connected or self._closing:
            return
        loop = asyncio.get_running_loop()
        now = loop.time()
        pids = {node.pid for node in self.state.nodes}
        # a node whose process the sound server doesn't tell may be the filter's: no restart for it
        unknown = {node.name for node in self.state.nodes if node.pid is None}
        wake: float | None = None
        for key, process in self._processes.items():
            if process.pid in pids or self._node_name(key) in unknown:
                self._missing.pop(key, None)
                continue
            since = self._missing.setdefault(key, now)
            if now - since >= NODE_GRACE:
                _LOGGER.warning(f"{self._name(key)}: its filter runs without its nodes, it starts again")
                self._missing[key] = now
                # with the backoff: it may lose them again at once
                process.terminate()
            else:
                wake = since + NODE_GRACE if wake is None else min(wake, since + NODE_GRACE)
        if wake is not None:
            self._node_timer = loop.call_at(wake, self._watch_nodes)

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
            self._fresh.discard(key)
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

    async def close(self, keep: bool = False) -> None:
        """
        Ends every filter, each after its streams were given back. `keep` leaves them running instead, with their
        streams and files, for the next daemon to adopt.
        """
        self._closing = True
        if self._node_timer is not None:
            self._node_timer.cancel()
            self._node_timer = None
        if keep:
            self._keeping = True
            if self._running:
                _LOGGER.info(f"Leaving {len(self._running)} filter(s) running for the next daemon")
            tasks = list(self._running.values())
            self._running.clear()
            for task in tasks:
                task.cancel()
            for task in tasks:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        else:
            for key in list(self._running):
                self._stop(key)
        await self._tasks.wait_closed()
