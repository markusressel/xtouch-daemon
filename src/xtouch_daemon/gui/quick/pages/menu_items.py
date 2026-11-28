"""
The entries of an `ActionMenu` (the menus Add of the pages). `menu_item` makes an entry with every key set, so QML
binds them without a guard.
"""

from typing import Any


def menu_item(
    action: str,
    text: str,
    icon: str = "",
    detail: str = "",
    enabled: bool = True,
    children: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    An entry: `action` is what the menu says when it is picked (empty for an entry that only opens), `detail` is rich
    text under `text`. With `children` (even none) the entry opens them under it instead of acting; `opens` says so.
    """
    return {
        "action": action,
        "text": text,
        "icon": icon,
        "detail": detail,
        "enabled": enabled,
        "opens": children is not None,
        "children": children or [],
    }
