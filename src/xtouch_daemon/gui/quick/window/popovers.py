"""
The contents of the popovers of the window that the shell fills: the keys (under the menus), the changes pill (what
the device runs and the file) and the sound server pill. Each function takes what it shows and returns a `Content`.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QClipboard, QDesktopServices, QGuiApplication

from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.gui.domain import sources
from xtouch_daemon.gui.domain.status import Status, Tone
from xtouch_daemon.gui.quick.details import Content, Entry
from xtouch_daemon.gui.quick.window.footer import AUDIO_ICONS
from xtouch_daemon.gui.quick.window.menus import flat, native
from xtouch_daemon.system.instance import Instance

KEYS_LISTS = (
    ("Up, Down", "Pick the one above or below"),
    ("Ctrl+Up, Ctrl+Down", "Move the candidate (Slots), the entry of a table"),
)
KEYS_DEVICE = (
    ("Left, Right, Home, End", "Pick a strip"),
    ("Ctrl+Left, Ctrl+Right", "Move its slot"),
    ("Esc", "End Simulate, close a popover"),
)
KEYS_EDIT = (
    "Cut, Copy, Paste, Duplicate, Remove and Rename are for the candidate, channel or state picked "
    "in the list that has the focus. In a field, the keys edit its text."
)


def keys_content(menu_data: list[dict[str, Any]]) -> Content:
    """The keys of the window, under the menus: those of the menus, the lists and the device."""

    def keys(menu_id: str) -> tuple[tuple[str, str], ...]:
        menu = next(item for item in menu_data if item["id"] == menu_id)
        return tuple(
            (", ".join(native(key) for key in item["keys"]), item["text"].replace("&", ""))
            for item in flat(menu["entries"])
            if item["keys"]
        )

    return Content(
        "Keyboard shortcuts",
        [
            Entry("Window", items=keys("file") + keys("view") + keys("help")),
            Entry("Edit", text=KEYS_EDIT, items=keys("edit")),
            Entry("Lists", items=KEYS_LISTS),
            Entry("Device", items=KEYS_DEVICE),
        ],
    )


def changes_content(changes: Status | None, path: Path, daemon: Instance | None) -> Content:
    """What the device runs, and the file: its path, to copy or to open its folder."""
    if changes is None:
        return Content("Configuration")
    clipboard = QGuiApplication.clipboard()
    assert isinstance(clipboard, QClipboard)
    entries = [
        # the pill clicked says it already: what it means, in the color of its tone
        Entry("Device", Status("", changes.tone), changes.tip),
        Entry(
            "File",
            path=str(path),
            actions=(
                ("Copy the path", lambda: clipboard.setText(str(path))),
                ("Open the folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))),
            ),
        ),
    ]
    if daemon is not None and daemon.config != path.resolve():
        entries.append(
            Entry(
                "Daemon's file",
                Status("another file", Tone.WARN),
                "Save and apply writes this file, which the daemon does not read.",
                path=str(daemon.config),
            )
        )
    return Content("Configuration", entries)


def audio_content(audio: AudioState, error: str | None, read_again: Callable[[], None]) -> Content:
    """What the GUI read from the sound server, or why it couldn't, and reading it again (it stays open)."""
    again = (("Read again", read_again),)
    if error is not None:
        entry = Entry(
            "",
            Status("not reachable", Tone.WARN),
            f"{error}\n\nThe forms suggest no names meanwhile: type them by hand.",
        )
        return Content("Sound server", [entry], actions=again)
    intro = (
        "The names the forms suggest for `device` and `match`. The GUI reads them itself: the daemon's own "
        "connection to the sound server is in the pill of the service."
    )
    entries = [
        Entry(
            kind,
            Status(str(len(items)), Tone.GOOD if items else Tone.NEUTRAL),
            "" if items else "None.",
            items=items,
            icon=AUDIO_ICONS[thing],
            # the inputs red, apart from the outputs
            hue=Tone.BAD if thing == "input" and items else None,
        )
        for (kind, items), (thing, _) in zip(sources.contents(audio), sources.counts(audio), strict=True)
    ]
    return Content("Sound server", entries, intro, again)
