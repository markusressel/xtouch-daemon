"""
Reading the configuration file, and its errors for people.
"""

import os
import re
import tomllib
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from pydantic import (
    ValidationError,
)

from xtouch_daemon.config.base import ConfigError, error_message, error_path, hinted
from xtouch_daemon.config.model import Config
from xtouch_daemon.config.permissions import check_safe
from xtouch_daemon.config.slots import setup, split

APP_NAME = "xtouch-daemon"


def default_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / APP_NAME / "config.toml"


def example_config() -> str:
    """The example configuration (`init-config`, the GUI's new file, and the defaults without a file)."""
    return resources.files("xtouch_daemon").joinpath("config.example.toml").read_text(encoding="utf-8")


@dataclass(frozen=True)
class Problem:
    """One error of a configuration: where it is, and what is wrong."""

    path: tuple[int | str, ...]
    """Where in the TOML data, e.g. `("device", "touchless_faders", 2)` for the third of `device.touchless_faders`."""
    message: str
    kind: str
    """The kind of error (pydantic's error type), e.g. `extra_forbidden` for an unknown option."""

    @property
    def location(self) -> str:
        """The path for people, e.g. `device.touchless_faders[3]`."""
        parts: list[str] = []
        for part in self.path:
            if isinstance(part, int) and parts:
                parts[-1] = f"{parts[-1]}[{part + 1}]"
            else:
                parts.append(str(part))
        return ".".join(parts)

    def __str__(self) -> str:
        return f"{self.location}: {self.message}"


def problems_of(error: ValidationError) -> list[Problem]:
    problems: list[Problem] = []
    for item in error.errors():
        problems.append(Problem(error_path(item["loc"]), error_message(item), item["type"]))
    return problems


def parse_config(text: str, source: str = "config", line_numbers: bool = False) -> Config:
    """The configuration of `text`; ConfigError with its problems, each with its line in the file if `line_numbers`."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{source} is not valid TOML: {e}") from e
    rest, slots = split(data)

    def place(line: str) -> str:
        return located(text, line) if line_numbers else line

    try:
        config = Config.model_validate(rest)
    except ValidationError as e:
        problems = "\n".join(f"  {place(hinted(str(problem)))}" for problem in problems_of(e))
        raise ConfigError(f"{source} has errors:\n{problems}") from e
    try:
        return setup(config, slots or {})
    except ConfigError as e:
        problems = "\n".join(f"  {place(hinted(line))}" for line in str(e).splitlines())
        raise ConfigError(f"{source} has errors:\n{problems}") from e


_WHERE = re.compile(r"^(?P<path>[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)(?P<rest>(?:\[\d+\])?(?: \([^)]*\))?:.*)$")


def located(text: str, line: str) -> str:
    """`line` (`channel.mic: ...`) with the line of the file it is about: `channel.mic (line 12): ...`."""
    match = _WHERE.match(line)
    if match is None:
        return line
    parts = match["path"].split(".")
    lines = text.splitlines()
    for count in range(len(parts), 0, -1):
        number = _line_of(lines, parts[:count])
        if number is not None:
            # the index of a candidate (`slots.3[0]`) stays at the path
            index = re.match(r"^\[\d+\]", match["rest"])
            kept = index[0] if index else ""
            return f"{match['path']}{kept} (line {number}){match['rest'][len(kept) :]}"
    return line


def _line_of(lines: list[str], parts: list[str]) -> int | None:
    """The line of the table `[a.b]` (or the key `b = ` below `[a]`) in the file, counted from 1."""
    header = re.compile(r"^\s*\[\[?" + r"\.".join(re.escape(part) for part in parts) + r"(?:\.[^\]]*)?\]\]?")
    for number, text in enumerate(lines, start=1):
        if header.match(text):
            return number
    if len(parts) == 2:
        key = re.compile(r"^\s*" + re.escape(parts[1]) + r"\s*=")
        table = False
        for number, text in enumerate(lines, start=1):
            if text.strip().startswith("["):
                table = text.strip() == f"[{parts[0]}]"
            elif table and key.match(text):
                return number
    return None


def load_config(path: Path | None = None) -> Config:
    """
    The configuration from the file. Without a file at the default path it is the example configuration (6 `auto`
    slots, the default input and the default output), so the daemon is useful right away. A file that other users
    can change is a ConfigError (see `check_safe()`).
    """
    return read_config(path)[0]


def read_config(path: Path | None = None) -> tuple[Config, str | None]:
    """Like `load_config()`, with the text it parsed: None for the example configuration."""
    explicit = path is not None
    path = path or default_config_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if explicit:
            raise ConfigError(f"{path} does not exist") from None
        return parse_config(example_config(), "the example configuration"), None
    except OSError as e:
        raise ConfigError(f"can't read {path}: {e}") from e
    check_safe(path)
    return parse_config(text, str(path), line_numbers=True), text
