"""
`run` and `test`.
"""

import asyncio
import logging
from pathlib import Path

import pytest

from tests.support.cli import CONFIG, invoke
from xtouch_daemon.audio.latency import Latencies
from xtouch_daemon.audio.media import MprisPlayers
from xtouch_daemon.cli import daemon as run_commands
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.config.model import Config
from xtouch_daemon.hardware.surface import Surface
from xtouch_daemon.hardware.transport import SocketPort
from xtouch_daemon.live.log import LogBuffer
from xtouch_daemon.system import instance, systemd


def test_test_runs_the_selftest_and_ends_quietly_on_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[object, ...]] = []

    async def selftest(device_name: str, echo: object, show_events: bool, surface: object = None) -> None:
        calls.append((device_name, show_events))
        raise KeyboardInterrupt

    monkeypatch.setattr(run_commands, "run_selftest", selftest)

    assert invoke("test", "--no-events").exit_code == 0
    assert calls == [("X-Touch-Ext", False)]


def test_run_starts_the_daemon_with_the_configuration(config_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[tuple[Config, Path | None]] = []
    sockets: list[Path] = []
    levels: list[int] = []
    surfaces: list[Surface | None] = []

    class FakeDaemon:
        def __init__(
            self,
            config: Config,
            backend: object,
            surface: Surface | None,
            config_path: Path | None,
            live_socket: Path,
            players: object,
            state_dir: Path,
            log: LogBuffer,
            last_good: str | None = None,
            latencies: object = None,
        ) -> None:
            started.append((config, config_path))
            # in the event loop: a custom channel starts its `watch` as it is built
            asyncio.get_running_loop()
            # the log for the GUI, from the start on
            assert log in logging.getLogger().handlers
            sockets.append(live_socket)
            surfaces.append(surface)
            # what it remembers, in the state directory of the user
            assert state_dir == instance.state_dir()
            assert state_dir.name == "xtouch-daemon"
            # the media players of the session
            assert isinstance(players, MprisPlayers)
            # the meters wait for the latency of the outputs
            assert isinstance(latencies, Latencies)

        async def run(self) -> None:
            pass

    monkeypatch.setattr(run_commands, "Daemon", FakeDaemon)
    monkeypatch.setattr(systemd, "setup_logging", levels.append)

    assert invoke("run", "-c", str(config_file), "--log-level", "debug").exit_code == 0
    assert started[0][0] == parse_config(CONFIG)
    assert started[0][1] == config_file
    assert sockets == [instance.socket_file()]
    assert levels == [10]
    # and not after it
    assert not [handler for handler in logging.getLogger().handlers if isinstance(handler, LogBuffer)]
    # the device of the configuration, unless the virtual one is asked for
    assert surfaces == [None]
    assert invoke("run", "-c", str(config_file), "--virtual-device").exit_code == 0
    virtual = surfaces[1]
    assert virtual is not None
    assert isinstance(virtual.port, SocketPort)
    assert virtual.port.path == instance.virtual_device_socket_file()
    assert virtual.device_name == "the virtual X-Touch-Ext"


def test_run_says_that_it_runs_and_a_second_one_does_not_start(
    config_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[instance.Instance | None] = []

    class FakeDaemon:
        def __init__(
            self,
            config: Config,
            backend: object,
            surface: Surface | None,
            config_path: Path | None,
            live_socket: Path,
            players: object,
            state_dir: Path,
            log: LogBuffer,
            last_good: str | None = None,
            latencies: object = None,
        ) -> None:
            pass

        async def run(self) -> None:
            seen.append(instance.running())

    monkeypatch.setattr(run_commands, "Daemon", FakeDaemon)
    monkeypatch.setattr(systemd, "setup_logging", lambda level: None)
    monkeypatch.setattr(instance, "_alive", lambda pid: True)

    assert invoke("run", "-c", str(config_file)).exit_code == 0
    assert seen[0] is not None
    assert seen[0].config == config_file.resolve()
    assert instance.running() is None

    instance.runtime_file().write_text('{"pid": 4242, "config": "/other.toml", "systemd": true}')
    result = invoke("run", "-c", str(config_file))
    assert result.exit_code == 1
    assert "xtouch-daemon runs already (process 4242, /other.toml)" in result.output
    assert len(seen) == 1


def test_install_service_writes_the_unit(config_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []
    monkeypatch.setattr(systemd.shutil, "which", lambda name: "/opt/bin/xtouch-daemon")
    monkeypatch.setattr(systemd, "run_command", lambda command: commands.append(command) or "")

    result = invoke("install-service")

    assert "ExecStart=/opt/bin/xtouch-daemon run" in systemd.unit_path().read_text()
    assert commands == [["systemctl", "--user", "daemon-reload"]]
    assert "systemctl --user enable --now xtouch-daemon.service" in result.output

    commands.clear()
    result = invoke("install-service", "--now")
    assert commands[-1] == ["systemctl", "--user", "enable", "--now", systemd.UNIT_NAME]
    assert "Start it with" not in result.output
