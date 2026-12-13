"""
The process manager of the filters: a filter that ends or can't start starts again with a backoff and its health is
the supervisor's, a new sound server starts it again at once, and its end gives the streams back before it ends.
"""

import asyncio
import os
from dataclasses import replace
from pathlib import Path

import pytest

from tests.support.audio import FakeBackend, output
from xtouch_daemon.audio import filters as filters_module
from xtouch_daemon.audio.boost import Boosts, node_name
from xtouch_daemon.audio.boost import Wanted as BoostWanted
from xtouch_daemon.audio.boost import filter_config as boost_config
from xtouch_daemon.audio.filters import ChildLauncher, Filters, SystemdLauncher
from xtouch_daemon.audio.loudness import LoudnessFilters
from xtouch_daemon.audio.model import DISCONNECTED, AudioState, Boost, Direction, NodeKind, OwnNode
from xtouch_daemon.system.tasks import Backoff, Health, Supervisor


class FakeProcess:
    """A filter's program that runs until `exit()` (or its end)."""

    def __init__(self, pid: int, log: list[str]) -> None:
        self.pid = pid
        self.code: int | None = None
        self._ended = asyncio.Event()
        self._log = log

    def exit(self, code: int) -> None:
        self.code = code
        self._ended.set()

    async def wait(self) -> int | None:
        await self._ended.wait()
        return self.code

    def terminate(self) -> None:
        self.exit(-15)

    async def end(self) -> None:
        if not self._ended.is_set():
            self._log.append(f"end {self.pid}")
            self.exit(-9)


class FakeLauncher:
    """Starts fake programs; `failing` start attempts raise OSError first."""

    def __init__(self, failing: int = 0) -> None:
        self.failing = failing
        self.started: list[tuple[float, str, str]] = []
        """When, which filter, and the configuration it started with."""
        self.processes: list[FakeProcess] = []
        self.log: list[str] = []

    async def start(self, name: str, config: Path) -> FakeProcess:
        self.started.append((asyncio.get_running_loop().time(), name, config.read_text()))
        if self.failing:
            self.failing -= 1
            raise FileNotFoundError(2, "No such file or directory", "pipewire")
        process = FakeProcess(100 + len(self.processes), self.log)
        self.processes.append(process)
        return process

    def config_of(self, pid: int) -> Path | None:
        return None

    def adopt(self, pid: int, config: Path) -> FakeProcess | None:
        return None


class Echo(Filters[str]):
    """A kind of filter for the tests: its configuration is its key, its end tells the log."""

    def __init__(self, directory: Path, launcher: FakeLauncher, supervisor: Supervisor) -> None:
        super().__init__(directory, FakeBackend(), installed=lambda: True, supervisor=supervisor, launcher=launcher)
        self.log = launcher.log
        self.streams = False
        self.release_time = 0.0

    def want(self, key: str) -> None:
        self._launch(key)

    def _name(self, key: str) -> str:
        return f"echo of {key}"

    def _component(self, key: str) -> str:
        return f"echo filter of {key}"

    def _path(self, key: str) -> Path:
        return self.directory / f"{key}.conf"

    def _is_file(self, name: str) -> bool:
        return name.endswith(".conf")

    def _node_name(self, key: str) -> str:
        return f"echo_{key}"

    def _config(self, key: str) -> str:
        return key

    async def _release(self, key: str) -> bool:
        self.log.append(f"release {key}")
        await asyncio.sleep(self.release_time)
        return self.streams

    def _ended(self, key: str) -> None:
        self.log.append(f"ended {key}")

    def _occupied(self, key: str) -> bool:
        return False


@pytest.fixture
def launcher() -> FakeLauncher:
    return FakeLauncher()


@pytest.fixture
def backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(filters_module, "BACKOFF", Backoff(first=2.0, longest=8.0))


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_a_filter_that_cannot_start_is_tried_again_with_a_backoff(tmp_path: Path, backoff: None) -> None:
    launcher = FakeLauncher(failing=4)
    supervisor = Supervisor()
    echo = Echo(tmp_path, launcher, supervisor)
    echo.want("a")
    await settle()
    # never a dead filter: it still runs for the daemon, and its health tells why it doesn't play
    assert echo.is_running("a")
    (health,) = supervisor.health()
    assert (health.name, health.state, health.error) == (
        "echo filter of a",
        Health.BACKING_OFF,
        "FileNotFoundError: [Errno 2] No such file or directory: 'pipewire'",
    )
    await asyncio.sleep(30)
    # 2, 4, 8, 8 s apart; the fifth start runs
    assert [round(at) for at, _, _ in launcher.started] == [0, 2, 6, 14, 22]
    assert [config for _, _, config in launcher.started] == ["a"] * 5
    assert supervisor.health()[0].state == Health.RUNNING
    assert echo.pids() == {100}
    await echo.close()
    assert supervisor.health() == ()


async def test_a_filter_that_ends_starts_again_after_the_backoff_and_at_once_with_a_new_sound_server(
    tmp_path: Path, launcher: FakeLauncher, backoff: None
) -> None:
    supervisor = Supervisor()
    echo = Echo(tmp_path, launcher, supervisor)
    echo.update(AudioState())
    echo.want("a")
    await settle()
    launcher.processes[0].exit(3)
    await asyncio.sleep(1)
    assert len(launcher.started) == 1
    assert supervisor.health()[0].error == "FilterEnded: the filter ended (3)"
    await asyncio.sleep(1)
    assert len(launcher.started) == 2

    # PipeWire restarted: the filter still runs, but its nodes went with the old one: at once, no failure
    echo.update(DISCONNECTED)
    echo.update(AudioState())
    await settle()
    assert [round(at) for at, _, _ in launcher.started] == [0, 2, 2]
    assert supervisor.health()[0].restarts == 1
    # the start of the daemon is no comeback
    echo.update(AudioState())
    await settle()
    assert len(launcher.started) == 3
    await echo.close()


async def test_the_end_gives_the_streams_back_before_the_filter_ends(tmp_path: Path, launcher: FakeLauncher) -> None:
    echo = Echo(tmp_path, launcher, Supervisor())
    echo.streams = True
    echo.want("a")
    await settle()
    assert (tmp_path / "a.conf").exists()
    await echo.close()
    assert launcher.log == ["release a", "end 100", "ended a"]
    assert not echo.is_running("a")
    assert not (tmp_path / "a.conf").exists()


async def test_a_filter_off_and_on_again_starts_after_its_end(tmp_path: Path, launcher: FakeLauncher) -> None:
    # e.g. the boost switched off and on in the mixer: the streams go back to the device first
    echo = Echo(tmp_path, launcher, Supervisor())
    echo.release_time = 1.0
    echo.want("a")
    await settle()
    echo._stop("a")  # pyright: ignore[reportPrivateUsage]
    echo.want("a")
    await asyncio.sleep(0.5)
    # the old one still gives its streams back, unkilled, and the new one waits
    assert launcher.log == ["release a"]
    assert len(launcher.started) == 1
    assert echo.is_running("a")
    await asyncio.sleep(1)
    assert launcher.log == ["release a", "end 100", "ended a"]
    assert [round(at, 1) for at, _, _ in launcher.started] == [0.0, 1.0]
    # the old end took nothing of the new one's
    assert echo.pids() == {101}
    assert (tmp_path / "a.conf").exists()
    await echo.close()


def test_a_filter_of_this_daemon_is_known_by_its_command_line(tmp_path: Path) -> None:
    proc, directory = tmp_path / "proc", tmp_path / "run"
    lines = {
        1: [b"pipewire", b"-c", str(directory / "loudness-browser.conf").encode()],
        # of another daemon (another runtime directory), and another program
        2: [b"/usr/bin/pipewire", b"-c", str(tmp_path / "other" / "loudness-browser.conf").encode()],
        3: [b"vim", b"-c", str(directory / "loudness-browser.conf").encode()],
    }
    for pid, arguments in lines.items():
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "cmdline").write_bytes(b"\0".join(arguments) + b"\0")
    loudness = LoudnessFilters(directory, FakeBackend(), launcher=ChildLauncher(proc=proc))
    boosts = Boosts(directory, FakeBackend(), launcher=ChildLauncher(proc=proc))

    assert [loudness.owns(pid) for pid in (1, 2, 3, 4)] == [True, False, False, False]
    # another kind's file
    assert not boosts.owns(1)


def script(path: Path, body: str) -> Path:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)
    return path


def test_the_launcher_is_a_scope_unit_with_a_user_manager_of_systemd_else_a_process(tmp_path: Path) -> None:
    runtime = tmp_path / "user"
    environ = {"XDG_RUNTIME_DIR": str(runtime)}
    assert type(filters_module.launcher(environ=environ, which=lambda _: "/usr/bin/systemd-run")) is ChildLauncher
    (runtime / "systemd").mkdir(parents=True)
    (runtime / "systemd" / "private").touch()
    assert isinstance(filters_module.launcher(environ=environ, which=lambda _: "/usr/bin/systemd-run"), SystemdLauncher)
    assert type(filters_module.launcher(environ=environ, which=lambda _: None)) is ChildLauncher


@pytest.mark.looptime(False)
async def test_a_scope_unit_runs_the_filter_and_one_left_from_before_stops_first(tmp_path: Path) -> None:
    log = tmp_path / "log"
    # `systemd-run` becomes the program: everything after `--`
    systemd_run = script(
        tmp_path / "systemd-run",
        f'echo "systemd-run $*" >> {log}; while [ "$1" != -- ]; do shift; done; shift; exec "$@"',
    )
    systemctl = script(tmp_path / "systemctl", f'echo "systemctl $*" >> {log}')
    pipewire = script(tmp_path / "pipewire", "exec sleep 60")
    config = tmp_path / "run" / "loudness-browser.conf"
    config.parent.mkdir()
    config.write_text("graph")
    runtime = tmp_path / "user"
    unit = filters_module.unit_name(config)
    assert unit.startswith("xtouch-filter-loudness-browser-")
    assert unit.endswith(".scope")
    (runtime / "systemd" / "transient").mkdir(parents=True)
    (runtime / "systemd" / "transient" / unit).touch()
    launcher = SystemdLauncher(str(pipewire), runtime=runtime, systemd_run=str(systemd_run), systemctl=str(systemctl))

    process = await launcher.start("loudness filter of browser", config)
    try:
        for _ in range(500):
            if len(log.read_text().splitlines()) == 2:
                break
            await asyncio.sleep(0.01)
    finally:
        await process.end()
    assert log.read_text().splitlines() == [
        f"systemctl --user stop {unit}",
        f"systemd-run --user --scope --quiet --collect --unit={unit} --description=xtouch-daemon: loudness filter "
        f"of browser --property=PartOf=pipewire.service --property=After=pipewire.service -- {pipewire} -c {config}",
    ]
    # another configuration, another unit
    config.write_text("another graph")
    assert filters_module.unit_name(config) != unit


@pytest.mark.looptime(False)
async def test_the_next_daemon_adopts_a_filter_that_ran_before_and_ends_it(tmp_path: Path) -> None:
    proc, config = tmp_path / "proc", tmp_path / "run" / "loudness-browser.conf"
    pipewire = script(tmp_path / "pipewire", "exec sleep 60")
    before = await ChildLauncher(str(pipewire)).start("loudness filter of browser", config)
    try:
        # in a session of its own: a Ctrl+C in the terminal of the daemon doesn't reach it
        assert os.getsid(before.pid) == before.pid
        (proc / str(before.pid)).mkdir(parents=True)
        (proc / str(before.pid) / "cmdline").write_bytes(b"\0".join([b"pipewire", b"-c", str(config).encode(), b""]))
        launcher = ChildLauncher(proc=proc)
        assert launcher.adopt(before.pid, tmp_path / "run" / "other.conf") is None
        adopted = launcher.adopt(before.pid, config)
        assert adopted is not None
        await adopted.end()
        assert await adopted.wait() is None
    finally:
        await before.end()
    assert await before.wait() == -9


class AdoptingLauncher(FakeLauncher):
    """Adopts the processes of `ran` (their pid and configuration file)."""

    def __init__(self, ran: dict[int, Path]) -> None:
        super().__init__()
        self.ran = ran

    def adopt(self, pid: int, config: Path) -> FakeProcess | None:
        return FakeProcess(pid, self.log) if self.ran.get(pid) == config else None


SPEAKER = "speaker"
OUT = (Direction.OUTPUT, SPEAKER)


def boosted_before(volume: int, pid: int = 42) -> AudioState:
    """The speaker with the boost of a daemon before: the speaker itself at `volume`."""
    device = replace(output(SPEAKER, volume=50), boost=10.0, boost_node=node_name(SPEAKER), fraction=0.5)
    boost = Boost(Direction.OUTPUT, SPEAKER, node_name(SPEAKER), volume, False, False, (), ())
    node = OwnNode(NodeKind.BOOST, node_name(SPEAKER), pid, index=3, device=SPEAKER)
    return AudioState(outputs=(device,), boosts=(boost,), default_output=SPEAKER, nodes=(node,))


async def test_a_boost_of_a_daemon_before_is_adopted_with_its_configuration_and_not_handed_over_again(
    tmp_path: Path,
) -> None:
    wanted = BoostWanted(10.0, "Speaker")
    config = tmp_path / f"{node_name(SPEAKER)}.conf"
    config.write_text(boost_config(*OUT, wanted))
    backend = FakeBackend()
    launcher = AdoptingLauncher({42: config})
    boosts = Boosts(tmp_path, backend, installed=lambda: True, launcher=launcher)
    settled: list[bool] = []
    boosts.on_settled = lambda: settled.append(True)
    boosts.want({OUT: wanted})
    await settle()
    # it waits for the sound server, then adopts the boost that plays: no new one, and the volume isn't divided again
    boosts.update(boosted_before(volume=150))
    await settle()
    assert launcher.started == []
    assert boosts.pids() == {42}
    assert boosts.settled() == {OUT}
    assert settled
    assert backend.calls == []
    await boosts.close(keep=True)
    assert launcher.log == []


async def test_a_filter_of_a_daemon_before_with_another_configuration_or_of_a_stranger_is_not_adopted(
    tmp_path: Path,
) -> None:
    config = tmp_path / f"{node_name(SPEAKER)}.conf"
    for ran, written in (({42: config}, BoostWanted(6.0, "Speaker")), ({}, BoostWanted(10.0, "Speaker"))):
        # another configuration (a new one starts, `audio.reconcile` moves the streams to it and ends the old one),
        # or the same of a stranger (another program, another daemon's directory)
        config.write_text(boost_config(*OUT, written))
        launcher = AdoptingLauncher(ran)
        boosts = Boosts(tmp_path, FakeBackend(), installed=lambda: True, launcher=launcher)
        boosts.update(boosted_before(volume=100))
        boosts.want({OUT: BoostWanted(10.0, "Speaker")})
        await settle()
        assert len(launcher.started) == 1
        assert boosts.pids() == {100}
        await boosts.close()


async def test_a_filter_whose_nodes_are_gone_starts_again(
    tmp_path: Path, launcher: FakeLauncher, backoff: None
) -> None:
    echo = Echo(tmp_path, launcher, Supervisor())
    echo.want("a")
    await settle()
    echo.update(AudioState(nodes=(OwnNode(NodeKind.LOUDNESS, "echo_a", 100),)))
    await asyncio.sleep(10)
    assert len(launcher.started) == 1
    # e.g. its filter-chain unloaded itself: the program runs on without nodes
    echo.update(AudioState())
    await asyncio.sleep(10)
    # after NODE_GRACE, and the backoff
    assert [round(at) for at, _, _ in launcher.started] == [0, 17]
    await echo.close()


async def test_a_stop_after_a_failure_leaves_the_filters_running(tmp_path: Path, launcher: FakeLauncher) -> None:
    echo = Echo(tmp_path, launcher, Supervisor())
    echo.streams = True
    echo.want("a")
    await settle()
    await echo.close(keep=True)
    # nothing given back, nothing ended: the next daemon adopts it by its file
    assert launcher.log == []
    assert (tmp_path / "a.conf").exists()
