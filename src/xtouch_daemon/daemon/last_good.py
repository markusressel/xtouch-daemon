"""
The last configuration that loaded, in the state directory of the daemon (`last-good.toml`, see
`docs/development/design/state-files.md`). A start with a file that has errors runs it instead of ending, so the
service doesn't fail over a typo or a configuration that newer code no longer takes; the next file that loads takes
over (see `Daemon.last_good`).
"""

import logging
import os
from pathlib import Path

from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.files import default_config_path, parse_config, read_config
from xtouch_daemon.config.model import Config
from xtouch_daemon.config.permissions import check_safe

_LOGGER = logging.getLogger(__name__)

LAST_GOOD_FILE_NAME = "last-good.toml"
"""The copy of the last configuration that loaded, in the state directory of the daemon."""
_HEADER = "# The last version of the configuration file that loaded: a start runs it while that file has errors.\n"
_SOURCE = "# file: "
"""The second line names the file it is a copy of: a copy of another file (`run -c`) is no copy of this one."""


def _source_line(config_path: Path | None) -> str:
    return f"{_SOURCE}{(config_path or default_config_path()).resolve()}\n"


def keep(path: Path, config_path: Path | None, text: str) -> None:
    """
    Keeps `text`, the text of `config_path` that loaded, as the last good configuration, readable by the user alone
    (it may hold secrets). Errors are logged: the daemon runs on without it.
    """
    content = _HEADER + _source_line(config_path) + text
    try:
        if path.read_text(encoding="utf-8") == content:
            return
    except OSError:
        pass
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.unlink(missing_ok=True)
        # whole or not at all
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(content)
        temporary.replace(path)
    except OSError as e:
        _LOGGER.warning(f"Can't keep the last good configuration in {path}: {e}")


def _load(path: Path, config_path: Path | None) -> Config | None:
    """The last good configuration of `config_path`; None (logged) without a usable one."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as e:
        _LOGGER.error(f"Can't read the last good configuration {path}: {e}")
        return None
    lines = text.splitlines(keepends=True)
    if len(lines) < 2 or lines[1] != _source_line(config_path):
        # the copy of another file
        return None
    try:
        check_safe(path)
        return parse_config(text, str(path))
    except ConfigError as e:
        _LOGGER.error(f"The last good configuration can't be used either: {e}")
        return None


def start_config(config_path: Path | None, state_dir: Path | None) -> tuple[Config, str | None]:
    """
    The configuration a start runs, and the errors of the file when that is the last good configuration instead (None
    while it is the file's). A file that loads becomes the last good configuration. A file with errors and no usable
    last good configuration (none yet, or one that the code no longer takes) raises its ConfigError, as without one.
    """
    path = state_dir / LAST_GOOD_FILE_NAME if state_dir is not None else None
    try:
        config, text = read_config(config_path)
    except ConfigError as e:
        last = _load(path, config_path) if path is not None else None
        if last is None:
            raise
        _LOGGER.error(f"{e}\nRunning the last configuration that loaded ({path}) until the file loads again")
        return last, str(e)
    if path is not None and text is not None:
        keep(path, config_path, text)
    return config, None
