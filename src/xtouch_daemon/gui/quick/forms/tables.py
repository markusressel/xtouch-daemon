"""
The logic of a list of tables (the `choices` of a strip) and of the devices as one list (`device` and `choices`): what
an entry of the list says of itself, how the list changes, and how `device` and `choices` are written. QML draws the
cards; what they say and what an edit makes of the list is decided here.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from xtouch_daemon.gui.domain.schema import Kind, Option

type Entry = dict[str, Any]

FOLDED = ("card", "profile")
"""Columns that stay folded while unset, behind a button of their own (`FOLD_TEXT`), when the table has a `device`."""
FOLD_TEXT = "Switch the sound card first"
FOLD_TIP = (
    "A digital output (e.g. HDMI) of a card that plays analog now is a profile of its card: the daemon switches the "
    "card to it first."
)
TABLE_PLACEHOLDERS = {
    "min_volume": "the channel's",
    "max_volume": "the channel's",
    "label": "the start of the description of the device",
    "port": "the one it plays to",
}
"""What an unset column takes, by name."""
HANDLE_TIP = "Drag to move it (or Ctrl+Up/Down): the order is the order they are picked in"
DEVICE_HELP = (
    "The devices, by node name or description (`xtouch-daemon list-devices`); none: the default device. With several "
    "(or wildcards like `bluez_output.*`), the strip shows the default one, and Select switches between them. ✎ gives "
    "an entry a label for the LCD, a profile of its sound card or a volume range; then each entry is one step of "
    "Select, the first of its devices that is there."
)

Describe = Callable[[str, object], str]
"""Names a value of a column of an entry in words (its detail), "" for what it does not know."""


def folds(columns: Sequence[Option]) -> bool:
    """Whether the card and profile of an entry fold: only in a table with a device, a card and a profile."""
    names = {column.name for column in columns}
    return {"device", "card", "profile"} <= names


def trim(detail: str) -> str:
    """A description without what the sound server adds: "Analog Stereo Output (active)" is "Analog Stereo Output"."""
    return detail.split(" (")[0].split(", ")[0]


def summary(entry: Mapping[str, Any], describe: Describe) -> tuple[str, list[str]]:
    """What an entry is in a line, and below it what it needs and its range, each only when it says something."""
    described = {
        name: describe(name, entry[name]) or str(entry[name])
        for name in ("long_label", "label", "name", "device", "profile", "card", "port")
        if entry.get(name) not in (None, "")
    }
    # an entry of choices has a label or a device, a target a name (and its value below it)
    title = (
        described.get("long_label")
        or described.get("label")
        or described.get("name")
        or described.get("device")
        or described.get("profile")
    )
    title = title or "New"
    lines: list[str] = []
    if "long_label" in described and "label" in described:
        # the long label is the title: the label is what the LCD shows
        lines.append(f"LCD: {described['label']}")
    if "name" in described and entry.get("value") not in (None, ""):
        lines.append(str(entry["value"]))
    if "label" in described and "device" in described:
        lines.append(described["device"])
    if "profile" in described and "device" in entry:
        lines.append(f'Switches its sound card to "{described["profile"]}" first')
    elif "profile" in described and "label" in described:
        lines.append(described["profile"])
    if "port" in described:
        lines.append(f"Port: {described['port']}")
    bottom, top = entry.get("min_volume"), entry.get("max_volume")
    if bottom is not None or top is not None:
        lines.append(
            f"Volume up to {top} %"
            if bottom is None
            else f"Volume from {bottom} %"
            if top is None
            else f"Volume {bottom} – {top} %"
        )
    return str(title), lines


def put(entries: list[Entry], index: int, name: str, value: Any) -> list[Entry]:
    """The list with an option of one entry set (None: removed). An index past the end adds entries."""
    result = [dict(entry) for entry in entries]
    while len(result) <= index:
        result.append({})
    if value is None:
        result[index].pop(name, None)
    else:
        result[index][name] = value
    return result


def move(entries: list[Entry], index: int, delta: int) -> tuple[list[Entry], int]:
    """The list with the entry at `index` moved by `delta` places (not past the ends), and where it is now."""
    target = max(0, min(len(entries) - 1, index + delta))
    if not entries or not 0 <= index < len(entries) or target == index:
        return [dict(entry) for entry in entries], index
    result = [dict(entry) for entry in entries]
    result.insert(target, result.pop(index))
    return result, target


def move_before(entries: list[Entry], index: int, before: int) -> tuple[list[Entry], int]:
    """The entry at `index` dropped before the one at `before` (`len(entries)`: at the end), and where it is."""
    result = [dict(entry) for entry in entries]
    if not 0 <= index < len(result):
        return result, index
    entry = result.pop(index)
    at = before - 1 if before > index else before
    at = max(0, min(len(result), at))
    result.insert(at, entry)
    return result, at


def remove(entries: list[Entry], index: int) -> list[Entry]:
    return [dict(entry) for position, entry in enumerate(entries) if position != index]


def committed(entries: list[Entry]) -> list[Entry] | None:
    """The entries for the file: those with something in them (a new one is not written before), None for none."""
    return [entry for entry in entries if entry] or None


def synced(draft: list[Entry], shown: list[Entry]) -> list[Entry]:
    """
    The entries a list shows: the draft (with the new entries that are still empty, wherever they are) while what
    it writes is what the file has, else what the file has (it changed from elsewhere, e.g. an undo).
    """
    return draft if (committed(draft) or []) == [dict(entry) for entry in shown] else [dict(entry) for entry in shown]


def draft_result(entries: list[Entry], opened: int) -> dict[str, Any]:
    """What QML takes of an edit of a list: its entries (with the empty ones), what is written, the open entry."""
    return {"entries": entries, "written": committed(entries), "opened": opened}


def draft_add(entries: list[Entry], opened: int) -> dict[str, Any]:
    """A new, empty entry at the end, open; it is not written before it has something in it."""
    return draft_result([*(dict(entry) for entry in entries), {}], len(entries))


def draft_put(entries: list[Entry], opened: int, index: int, values: Mapping[str, Any]) -> dict[str, Any]:
    """Options of one entry set (None: removed)."""
    result = entries
    for name, value in values.items():
        result = put(result, index, name, value)
    return draft_result(result, opened)


def draft_remove(entries: list[Entry], opened: int, index: int) -> dict[str, Any]:
    """An entry removed; the open one stays open (or closes when it was removed)."""
    shifted = -1 if opened == index else opened - 1 if opened > index else opened
    return draft_result(remove(entries, index), shifted)


def draft_move(entries: list[Entry], opened: int, index: int, delta: int) -> dict[str, Any]:
    """An entry moved by `delta` places; the open one goes with it."""
    moved, at = move(entries, index, delta)
    return draft_result(moved, at if opened == index else _follow(opened, index, at))


def draft_drop(entries: list[Entry], opened: int, index: int, before: int) -> dict[str, Any]:
    """An entry dropped before another; the open one goes with it."""
    moved, at = move_before(entries, index, before)
    return draft_result(moved, at if opened == index else _follow(opened, index, at))


def _follow(opened: int, index: int, at: int) -> int:
    """Where the entry that was open at `opened` is after the one at `index` went to `at`."""
    if opened < 0 or index == at:
        return opened
    if index < opened <= at:
        return opened - 1
    if at <= opened < index:
        return opened + 1
    return opened


def card_of(extra: Mapping[str, Any]) -> dict[str, Any]:
    """What picking a device that is only in another profile of its card sets besides it: the card and the profile."""
    if not extra.get("card"):
        return {}
    return {"card": extra["card"], **({"profile": extra["profile"]} if extra.get("profile") else {})}


def entries_of(device: object, choices: object) -> list[Entry]:
    """The list of the row of the devices, from `device` (a name or a list of them) or `choices` (tables)."""
    if isinstance(choices, list | tuple) and choices:
        return [dict(choice) for choice in choices if isinstance(choice, Mapping)]  # pyright: ignore[reportUnknownVariableType]
    names = (device,) if isinstance(device, str) else device if isinstance(device, list | tuple) else ()
    return [{"device": name} for name in names]  # pyright: ignore[reportUnknownVariableType]


def written(entries: list[Entry]) -> tuple[str | list[str] | None, list[Entry] | None]:
    """
    `device` and `choices` for the list (None: unset): the names alone while no entry has more than its device (one
    as a name), else the tables. Entries with nothing in them are not written.
    """
    entries = [entry for entry in entries if entry]
    if any(set(entry) - {"device"} for entry in entries):
        return None, entries
    names = [str(entry["device"]) for entry in entries]
    if not names:
        return None, None
    return names[0] if len(names) == 1 else names, None


def device_option(device: Option, choices: Option) -> Option:
    """The option of the one row of the devices."""
    return Option("device", Kind.TABLES, DEVICE_HELP, device.default, False, columns=choices.columns)
