"""
The names and numbers of an option of the kind `MAPPING` (e.g. `[boost] outputs`, the decibels of each output) as the
rows of its field, and back: a row is `{"name": ..., "number": ...}`. The rows keep what the file can't: their order
while typing, a new row whose name is still empty, a second row with the same name (shown as a problem).
"""

from collections.abc import Mapping, Sequence
from typing import Any

type Row = dict[str, Any]


def rows_of(value: object) -> list[Row]:
    """The rows of what the file has: a row per name, in its order; none for anything but a table."""
    if not isinstance(value, Mapping):
        return []
    return [{"name": str(name), "number": number} for name, number in value.items()]


def _number(row: Mapping[str, Any]) -> float | None:
    number = row.get("number")
    return number if isinstance(number, int | float) and not isinstance(number, bool) else None


def _name(row: Mapping[str, Any]) -> str:
    name = row.get("name")
    return name.strip() if isinstance(name, str) else ""


def written(rows: Sequence[Mapping[str, Any]]) -> dict[str, float] | None:
    """
    What goes into the file: each name with its number, the first row of a name wins. A row without a name or a number
    is left out; None (not set) when no row is left.
    """
    result: dict[str, float] = {}
    for row in rows:
        name, number = _name(row), _number(row)
        if name and number is not None and name not in result:
            result[name] = number
    return result or None


def synced(draft: Sequence[Mapping[str, Any]], shown: object) -> list[Row]:
    """The rows a field shows: its draft while the draft writes what the file has (an undo did not change it)."""
    if draft and written(draft) == (dict(shown) if isinstance(shown, Mapping) and shown else None):
        return [dict(row) for row in draft]
    return rows_of(shown)


def duplicates(rows: Sequence[Mapping[str, Any]]) -> list[bool]:
    """For each row, whether an earlier row has its name: the file keeps only the first."""
    seen: set[str] = set()
    result: list[bool] = []
    for row in rows:
        name = _name(row)
        result.append(bool(name) and name in seen)
        seen.add(name)
    return result


def put(rows: Sequence[Mapping[str, Any]], index: int, key: str, value: Any) -> list[Row]:
    """The rows with `key` (`name` or `number`) of the row `index` set to `value`."""
    changed = [dict(row) for row in rows]
    if 0 <= index < len(changed):
        changed[index][key] = value
    return changed


def added(rows: Sequence[Mapping[str, Any]], number: float) -> list[Row]:
    """The rows with a new one at the end: no name yet, `number` to start from."""
    return [*(dict(row) for row in rows), {"name": "", "number": number}]


def removed(rows: Sequence[Mapping[str, Any]], index: int) -> list[Row]:
    return [dict(row) for position, row in enumerate(rows) if position != index]
