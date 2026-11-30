"""
What the commands share: the option for the configuration file, and reading it; `--json` and writing JSON.
"""

import dataclasses
import json
from pathlib import Path

import click

from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.files import default_config_path, load_config
from xtouch_daemon.config.model import Config

CONFIG_OPTION = click.option(
    "-c",
    "--config",
    "config_path",
    type=click.Path(path_type=Path, dir_okay=False),
    default=None,
    help=f"The configuration file [default: {default_config_path()}]",
)


def load_or_fail(config_path: Path | None) -> Config:
    try:
        return load_config(config_path)
    except ConfigError as e:
        raise click.ClickException(str(e)) from e


JSON_OPTION = click.option(
    "--json", "as_json", is_flag=True, help="Print JSON instead of text, for scripts and coding agents."
)


def _plain(value: object) -> object:
    """What `json` can't write by itself: dataclasses as objects, sets as sorted lists."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, set | frozenset):
        return sorted(value, key=str)  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    raise TypeError(f"{type(value).__name__} is not JSON")


def echo_json(data: object) -> None:
    """Prints `data` as indented JSON."""
    click.echo(json.dumps(data, indent=2, ensure_ascii=False, default=_plain))
