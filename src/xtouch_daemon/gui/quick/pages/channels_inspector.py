"""What the right of the page Channels shows of the entry picked, as plain data for QML (no Qt here)."""

from collections.abc import Mapping
from typing import Any

from xtouch_daemon.gui.domain import docs
from xtouch_daemon.gui.domain.channels import BUILT_IN_POOLS, CHANNEL_TYPES, uses
from xtouch_daemon.gui.domain.slots_document import OptionPath
from xtouch_daemon.gui.quick.pages.channels_list import CUSTOM_POOL, NOT_USED, POOL_KINDS, POOLS

POOL_TITLES = {"apps": "Pool of applications", "people": "Pool of people"}


def about(selection: OptionPath, key: str) -> tuple[str, str]:
    """What the type of the channel (or the pool) is, and where the documentation explains it."""
    if key in CHANNEL_TYPES:
        from xtouch_daemon.config.strip import STRIP_TYPE_MEANINGS

        strip = CHANNEL_TYPES[key].strip
        return STRIP_TYPE_MEANINGS.meanings[strip], docs.url(docs.STRIP_TYPES[strip])
    if selection in POOLS:
        what = next(what for name, _, _, what in BUILT_IN_POOLS if name == selection[1])
        return f"A pool: {what}. Each member gets a slot of its own.", docs.page_link("channels") or ""
    return POOL_KINDS.get(key, POOL_KINDS[CUSTOM_POOL]), docs.page_link("channels") or ""


def title_of(selection: OptionPath, key: str, values: Mapping[str, Any]) -> str:
    """The title of the entry: the type of a channel, the kind of a pool."""
    if selection[0] == "channel":
        return CHANNEL_TYPES[key].title
    if selection in POOLS:
        title = next(title for name, title, *_ in BUILT_IN_POOLS if name == selection[1])
        return f"{title}: [pool.{selection[1]}]"
    return POOL_TITLES.get(str(values.get("pool", {}).get(selection[1], {}).get("kind")), "Pool of channels")


def inspector_info(selection: OptionPath, key: str, values: Mapping[str, Any], start: str) -> dict[str, Any]:
    """The entry picked: title, id, about, where it is used and the key of its form (`start`: the page's first hint)."""
    text, link = about(selection, key)
    return {
        "kind": selection[0],
        "name": str(selection[1]),
        "title": title_of(selection, key, values),
        "mine": selection not in POOLS,
        "about": text,
        "link": link,
        "where": list(uses(values, str(selection[-1]))),
        "none": NOT_USED,
        "formKey": key,
        "start": start,
    }
