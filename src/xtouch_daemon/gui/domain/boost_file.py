"""
The boosts of `[boost]` as the mixer reads and changes them: the decibels of a device, and the table after a change of
them, written into the configuration file with the editor's `SlotsDocument` (comments and order stay). Also the
`loudness` the mixer's switch writes into a channel that has none yet (`write_loudness()`).

The rule of a change, so it changes what the user means and nothing else:

- A key with the node name of the device gets the new value.
- Else the key that matches it (a wildcard, a description) gets it, if it matches no other device that is there.
- Else a key with the node name of the device is added: it wins over the others (`audio.boost.matching()`).
- 0 is no boost: a key of its own goes, unless another key matches the device, which 0 then overrides.
"""

import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path

from xtouch_daemon.audio.boost import matching
from xtouch_daemon.audio.model import Direction

TABLES = {Direction.OUTPUT: "outputs", Direction.INPUT: "inputs"}
"""The table of `[boost]` of each direction."""

type Keys = Mapping[str, float]
"""A table of `[boost]`: the decibels by key (node name, description or wildcard)."""


def decibels_of(keys: Keys, name: str, description: str) -> float:
    """The decibels the table gives a device: of the key that wins, 0 for none."""
    found = matching(keys, name, description)
    return keys[found[0]] if found else 0.0


def changed(
    keys: Keys, name: str, description: str, others: Iterable[tuple[str, str]], decibels: float
) -> dict[str, float]:
    """
    The table after the device of `name` and `description` got `decibels` (see the module); `others` are the node
    names and descriptions of the other devices of its direction that are there.
    """
    result = dict(keys)
    found = matching(keys, name, description)
    if found and found[0] != name and not any(matching([found[0]], *other) for other in others if other[0] != name):
        key = found[0]
    else:
        key = name
    if decibels <= 0 and not [each for each in found if each != key]:
        result.pop(key, None)
    else:
        result[key] = decibels
    return result


def read(path: Path) -> dict[Direction, dict[str, float]]:
    """The tables of `[boost]` of the file; empty ones without a file or one that can't be read."""
    try:
        section = tomllib.loads(path.read_text(encoding="utf-8")).get("boost", {})
    except OSError, tomllib.TOMLDecodeError:
        section = {}
    tables = (
        {direction: section.get(table, {}) for direction, table in TABLES.items()} if isinstance(section, dict) else {}
    )
    return {
        direction: {str(key): float(value) for key, value in table.items() if isinstance(value, int | float)}
        for direction, table in tables.items()
        if isinstance(table, dict)
    }


def write_loudness(path: Path, channel: str) -> None:
    """
    Writes `loudness = "on"` into `[channel.<channel>]` of the file: the mixer's switch of a channel that has no
    `loudness` yet. `ConfigError` (and nothing written) while the file has problems.
    """
    from xtouch_daemon.gui.domain.slots_document import SlotsDocument

    document = SlotsDocument.open(path)
    document.set(("channel", channel, "loudness"), "on")
    document.save()


def write(path: Path, changes: Iterable[tuple[Direction, str, str, tuple[tuple[str, str], ...], float]]) -> None:
    """
    Writes changes of boosts into the file (each: the direction, node name and description of the device, the other
    devices of its direction, its decibels). `ConfigError` (and nothing written) while the file has problems.
    """
    # the editor's document only here: the mixer starts without it
    from xtouch_daemon.gui.domain.slots_document import SlotsDocument

    document = SlotsDocument.open(path)
    for direction, name, description, others, decibels in changes:
        where = ("boost", TABLES[direction])
        keys = changed(document.get(where, {}), name, description, others, decibels)
        if keys:
            document.set(where, keys)
        else:
            document.unset(where)
    document.save()
