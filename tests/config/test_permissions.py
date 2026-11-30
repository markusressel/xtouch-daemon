"""
Files of the configuration that other users can change: refused, as OpenSSH's StrictModes does.
"""

import logging
import os
import stat
from pathlib import Path

import pytest

from tests.support.cli import CONFIG
from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.files import load_config
from xtouch_daemon.config.permissions import check_safe, problem
from xtouch_daemon.config.sections import MqttConfig

ME = os.geteuid()


class Status:
    def __init__(self, uid: int, mode: int) -> None:
        self.st_uid, self.st_mode = uid, mode


@pytest.fixture
def config(tmp_path: Path) -> Path:
    directory = tmp_path / "xtouch-daemon"
    directory.mkdir(mode=0o755)
    directory.chmod(0o755)
    path = directory / "config.toml"
    path.write_text(CONFIG)
    path.chmod(0o644)
    return path


def test_a_file_of_the_user_or_root_that_only_they_write_is_safe() -> None:
    assert problem(Path("/x"), Status(1000, stat.S_IFREG | 0o644), 1000) is None
    assert problem(Path("/x"), Status(0, stat.S_IFDIR | 0o755), 1000) is None
    # read and run by others is fine
    assert problem(Path("/x"), Status(1000, stat.S_IFREG | 0o755), 1000) is None


def test_a_file_others_can_write_is_unsafe_and_the_error_says_how_to_fix_it() -> None:
    for mode in (0o664, 0o646, 0o666):
        found = problem(Path("/c/config.toml"), Status(1000, stat.S_IFREG | mode), 1000)
        assert found == (
            "other users can change /c/config.toml, so the daemon does not use it: "
            "fix it with `chmod go-w /c/config.toml`"
        )
    # also root's
    assert problem(Path("/etc"), Status(0, stat.S_IFDIR | 0o775), 1000) is not None


def test_a_safe_configuration_loads(config: Path) -> None:
    check_safe(config)
    assert load_config(config).slots.channels


def test_a_configuration_others_can_change_is_refused(config: Path) -> None:
    config.chmod(0o666)

    with pytest.raises(ConfigError, match=rf"other users can change {config}.*`chmod go-w {config}`"):
        load_config(config)


def test_a_secret_others_can_read_is_a_warning(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    secret = tmp_path / "password"
    secret.write_text("hunter2\n")
    secret.chmod(0o644)

    with caplog.at_level(logging.WARNING):
        assert MqttConfig(host="b", password_file=secret).resolve_password() == "hunter2"

    assert f"mqtt.password_file: other users can read {secret}. Keep it to you with `chmod go-rw {secret}`" in (
        caplog.text
    )
