"""
What the filters of the daemon in PipeWire share: the loudness filters of channels (`audio.loudness`) and the boosts
of sound devices (`audio.boost`). Each filter is a `pipewire -c <file>` of its own, with a filter-chain in its
configuration; `Filters` runs them, and the two modules add their graphs and what they do with the streams.

A filter runs as a component of the supervisor (`system.tasks.Supervisor`), named like "loudness filter of browser":
one that ends, or whose program can't start (an `OSError`), starts again after `BACKOFF`, longer each time in a row,
and its health is in the status line, the live view and the metrics like that of every other part. When the sound
server comes back after it was lost, every filter starts again at once: a filter keeps running when PipeWire
restarts, but its nodes went with the old PipeWire; also one that ended while the sound server was lost (its scope
unit stops with PipeWire). A filter whose program runs but whose nodes are gone (its filter-chain unloaded itself)
starts again at once after `NODE_GRACE` (`FIRST_NODE_GRACE` for its first nodes).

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
import itertools
import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Callable, Coroutine, Iterable, Mapping
from pathlib import Path
from typing import IO, Any, Protocol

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
"""Seconds a filter's program may run without its nodes, after the sound server had them, before it starts again."""
FIRST_NODE_GRACE = 30.0
"""
Seconds a filter's program may take for its first nodes before it starts again: loading the plugins can take long, at
login.
"""
EXEC_TIMEOUT = 5.0
"""Seconds `systemd-run` may take to make the scope unit and become the filter's program."""
EXEC_POLL = 0.005
"""Seconds between the looks whether `systemd-run` became the program."""
STAY_LOADED: dict[str, Any] = {"session.suspend-timeout-seconds": 0}
"""
The properties of both nodes of every filter: WirePlumber never suspends them. A filter-chain frees its plugins and
loads them again when it plays after a suspend (by default 5 s of silence), and LSP Plugins (1.2.37) can deadlock
then: `SharedMutex::unlock()` clears its owner after it let go of the lock, so a thread that takes the lock in between
never lets go of it. The main thread of the filter hangs, and with it every output the filter is linked to. An idle
filter takes no CPU time, and the outputs and microphones sleep as before.
"""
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

    def _popen(self, argv: list[str], stderr: int | IO[bytes] = subprocess.DEVNULL) -> subprocess.Popen[bytes]:
        # not asyncio's: its transport kills the process when it is closed or collected, the end of the daemon too
        return subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=stderr, start_new_session=True
        )

    @staticmethod
    def _process(popen: subprocess.Popen[bytes]) -> FilterProcess:
        try:
            return FilterProcess(popen.pid, os.pidfd_open(popen.pid), popen)
        except OSError:
            # e.g. out of file descriptors: the program must not run on unwaited
            popen.kill()
            popen.wait()
            raise

    async def start(self, name: str, config: Path) -> FilterProcess:
        return self._process(self._popen(self._argv(name, config)))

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


def _cmdline(pid: str) -> bytes:
    """The command line of a process in the real /proc (`self`: of the daemon), empty when it can't be read."""
    try:
        return (Path("/proc") / pid / "cmdline").read_bytes()
    except OSError:
        return b""


_starts = itertools.count(1)
"""The starts of scope units by this daemon, for their names."""


def unit_name(config: Path) -> str:
    """
    A new scope unit of the filter with the file `config`, e.g. `xtouch-filter-loudness-browser-4242-1.scope`: with the
    daemon's process and a count, so it never takes the name of a unit that still runs (one of a daemon before that
    was not adopted ends by `audio.reconcile`, after its streams moved).
    """
    return f"{UNIT_PREFIX}{re.sub(r'[^A-Za-z0-9_.-]', '_', config.stem)}-{os.getpid()}-{next(_starts)}.scope"


class SystemdLauncher(ChildLauncher):
    """
    Runs each filter in a scope unit of its own of the user manager of systemd (`systemd-run --user --scope`): out of
    the cgroup of the daemon's service, which systemd ends when the daemon stops or crashes. The program is still a
    child of the daemon (`systemd-run` becomes it). The unit stops with PipeWire (`PartOf=`): the filter's nodes are
    gone then anyway. Starting it again is the daemon's, not systemd's. When `systemd-run` fails before it becomes the
    program (the user manager is gone), that start runs the program as `ChildLauncher` does, with the error logged.
    """

    def __init__(self, program: str = "pipewire", proc: Path = PROC, *, systemd_run: str = "systemd-run") -> None:
        super().__init__(program, proc)
        self.systemd_run = systemd_run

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
        with tempfile.TemporaryFile() as errors:
            popen = self._popen(self._argv(name, config), stderr=errors)
            try:
                became = await self._became_program(popen)
            except BaseException:
                popen.kill()
                popen.wait()
                raise
            if became:
                return self._process(popen)
            if popen.poll() is None:
                popen.kill()
            code = popen.wait()
            errors.seek(0)
            lines = errors.read().decode(errors="replace").strip().splitlines()
        _LOGGER.warning(
            f"{name}: {self.systemd_run} failed ({code}){': ' + lines[-1] if lines else ''}, the filter runs as a "
            "process of the daemon this time (it ends with the daemon's unit)"
        )
        return self._process(self._popen(ChildLauncher._argv(self, name, config)))

    async def _became_program(self, popen: subprocess.Popen[bytes]) -> bool:
        """
        Whether `systemd-run` became the program within `EXEC_TIMEOUT`: its command line is neither its own nor the
        daemon's (the child between the fork and the exec still has that one). False when it ended before, or hangs.
        The program may run by another path than `program` names, e.g. `/usr/bin/pipewire` for `pipewire`.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + EXEC_TIMEOUT
        mine = Path(self.systemd_run).name
        own = _cmdline("self")
        while loop.time() < deadline:
            if popen.poll() is not None:
                return False
            # its own child: the real /proc (a script's interpreter is first, the script second)
            cmdline = _cmdline(str(popen.pid)) or own
            names = [Path(argument.decode(errors="replace")).name for argument in cmdline.split(b"\0")[:2]]
            if cmdline != own and mine not in names:
                return True
            await asyncio.sleep(EXEC_POLL)
        return False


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
        return SystemdLauncher(program)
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
        self._had_nodes: set[K] = set()
        """The filters whose program the sound server had nodes of (see `FIRST_NODE_GRACE`)."""
        self._connected = asyncio.Event()
        """Set while the sound server is connected."""
        self._node_timer: asyncio.TimerHandle | None = None
        self._tasks = Tasks()
        self._warned = False
        self._lost = False
        """Whether the sound server was lost since the daemon was connected to it."""
        self._closing = False
        """Whether `close()` began: nothing starts any more (a command of Home Assistant, a new state)."""
        self._kept: set[K] = set()
        """The filters `close(keep=True)` leaves running, for the next daemon."""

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
            self._connected.set()
        else:
            self._connected.clear()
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
        # whole or not at all: the next daemon adopts a filter by it
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_text(self._config(key))
        temporary.replace(path)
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
                if key in self._kept and isinstance(adopted, FilterProcess):
                    adopted.close()
                elif key not in self._kept:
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
            self._had_nodes.discard(key)
            self._watch_nodes()
            try:
                code = await process.wait()
            finally:
                if self._processes.get(key) is process:
                    del self._processes[key]
                    self._missing.pop(key, None)
                # only the wanted ones: one that ends right now ends
                if key in self._kept and isinstance(process, FilterProcess):
                    process.close()
                elif key not in self._kept:
                    await process.end()
            if key in self._restarting:
                self._restarting.discard(key)
                continue
            if not self.state.connected:
                # e.g. its scope unit stopped with PipeWire: no failure, it starts with the sound server
                await self._connected.wait()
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
                self._had_nodes.add(key)
                continue
            since = self._missing.setdefault(key, now)
            grace = NODE_GRACE if key in self._had_nodes else FIRST_NODE_GRACE
            if now - since >= grace:
                _LOGGER.warning(f"{self._name(key)}: its filter runs without its nodes, it starts again")
                self._missing[key] = now
                # at once, no failure: the grace keeps it from a loop
                self._restarting.add(key)
                process.terminate()
            else:
                wake = since + grace if wake is None else min(wake, since + grace)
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
        if await self._until_left(key):
            await asyncio.sleep(LEAVE_SETTLE)

    async def _until_left(self, key: K) -> bool:
        """
        Waits until the sound server tells that nothing plays to (records) the filter any more, at most
        `LEAVE_TIMEOUT`: it tells once PipeWire linked them elsewhere, not when it took the move. Whether they left.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + LEAVE_TIMEOUT
        while self._occupied(key):
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(0.05)
        return True

    async def _set_params(self, key: K, node: str, pairs: str) -> bool:
        """
        Sets controls of the running filter (`"name" value` pairs) on its node, by `pw-cli`; whether it did. Then its
        file holds them (for the next daemon to adopt it), unless it ends meanwhile (its file is gone then).
        """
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
            return False
        try:
            code = await asyncio.wait_for(process.wait(), SET_TIMEOUT)
        except TimeoutError:
            code = None
        finally:
            await end(process)
        if code != 0:
            _LOGGER.warning(f"{self._name(key)}: {self.pw_cli} could not set the filter ({code})")
            return False
        if key in self._running:
            self._write(key)
        return True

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
            self._kept = set(self._running)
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
