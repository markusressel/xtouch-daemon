"""
A start with a file that has errors runs the last configuration that loaded, until the file loads again.
"""

from pathlib import Path

import pytest

from tests.support.audio import FakeBackend
from tests.support.daemon import QUIET, SPEAKER, Notifications
from tests.support.hardware import RecordingSurface
from tests.support.tasks import settle
from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.daemon.last_good import LAST_GOOD_FILE_NAME, start_config
from xtouch_daemon.daemon.lifecycle import Daemon
from xtouch_daemon.live.messages import text_hash

BROKEN = '[channel.x]\ntype = "loud"\n'


async def test_a_start_with_errors_runs_the_last_good_configuration_until_the_file_loads(
    config_path: Path,
    tmp_path: Path,
    surface: RecordingSurface,
    backend: FakeBackend,
    notifications: Notifications,
) -> None:
    state = tmp_path / "state"
    # a start that loads keeps the file
    config, errors = start_config(config_path, state)
    assert errors is None
    copy = state / LAST_GOOD_FILE_NAME
    assert copy.stat().st_mode & 0o777 == 0o600

    config_path.write_text(BROKEN)
    config, errors = start_config(config_path, state)
    assert config == parse_config(SPEAKER)
    assert errors is not None
    assert "type" in errors

    daemon = Daemon(config, backend, surface, config_path, capture_command=QUIET, state_dir=state, last_good=errors)
    assert daemon.snapshot().last_good
    # the GUI must not take the broken file for the one the daemon runs
    assert daemon.file_taken is None
    assert "running the last good configuration" in daemon._status()

    fixed = SPEAKER.replace('"Speaker"', '"Desk"')
    config_path.write_text(fixed)
    assert daemon.reload()
    assert daemon.last_good is None
    assert not daemon.snapshot().last_good
    assert daemon.file_taken == text_hash(fixed)
    assert copy.read_text().endswith(fixed)
    daemon.mixer.close()
    daemon.stop()
    await settle()


@pytest.mark.parametrize("copy", ["none", "broken", "of another file"])
def test_a_start_with_errors_and_no_usable_copy_fails_as_before(config_path: Path, tmp_path: Path, copy: str) -> None:
    state = tmp_path / "state"
    other = tmp_path / "other.toml"
    other.write_text(SPEAKER)
    if copy == "broken":
        start_config(config_path, state)
        # e.g. newer code no longer takes it
        (state / LAST_GOOD_FILE_NAME).write_text((state / LAST_GOOD_FILE_NAME).read_text() + BROKEN)
    elif copy == "of another file":
        start_config(other, state)
    config_path.write_text(BROKEN)

    with pytest.raises(ConfigError, match="has errors"):
        start_config(config_path, state)
