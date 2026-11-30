import re

from tests.support.paths import DOCS
from xtouch_daemon.config import presets
from xtouch_daemon.config.presets import PRESETS, Kind, Preset

STREAMS_ONLY = {
    "toys": Preset("toys", "Toys", streams=("rattle",)),
    "daemons": Preset("daemons", "Daemons", processes=("systemd",)),
}
"""Presets for one kind of list each, which the real ones don't have."""

PAGE = DOCS / "configuration" / "presets.md"


def test_a_preset_stands_for_its_names_and_plain_names_stay():
    assert presets.expand(("kodi", "@video", "vlc"), Kind.STREAMS) == (
        "kodi",
        "vlc",
        "mpv",
        "celluloid",
        "totem",
        "haruna",
        "clapper",
        "mplayer",
    )


def test_a_preset_stands_for_other_names_in_lists_of_processes():
    assert presets.expand(("@steam-games",), Kind.STREAMS) == (
        "steam_app_",
        ".exe",
        "wine-preloader",
        "wine64-preloader",
    )
    assert presets.expand(("@steam-games", "@games"), Kind.PROCESSES) == ("reaper", "wineserver")


def test_every_preset_is_for_some_list_and_has_a_description():
    for name, preset in PRESETS.items():
        assert name == preset.name
        assert re.fullmatch(r"[a-z][a-z-]*", name)
        assert preset.kinds
        assert preset.description
        assert preset.entry == f"@{name}"


def test_the_page_of_the_presets_has_the_table_of_the_code():
    text = PAGE.read_text(encoding="utf-8")
    start, end = "<!-- presets: start -->\n", "\n<!-- presets: end -->"
    assert text[text.index(start) + len(start) : text.index(end)] == presets.markdown_table()
