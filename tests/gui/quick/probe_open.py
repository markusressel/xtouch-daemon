"""
How long the window takes to open each page and each form of the page Channels the first time, and the longest time
the window stood still meanwhile (the stutter a user sees). Not a test (its name doesn't start with `test_`, so the
suite leaves it out): `just probe` runs it. Run it twice and take the second numbers: the first run fills Qt's cache
of compiled QML on disk.
"""

import time
from collections.abc import Callable

import pytest
from PyQt6.QtCore import QCoreApplication

from tests.gui.quick.slots_helpers import snapshot, tell
from tests.support.quick import Ui
from xtouch_daemon.gui.quick.pages.settings import SETTINGS_NAV

QUIET_ROUNDS = 5
"""Rounds of the event loop without anything being built after which an opening counts as done."""


def opening(ui: Ui, open_it: Callable[[], object], label: str) -> None:
    """Opens something and turns the event loop until nothing is built any more; prints the times, in ms."""
    blocks: list[float] = []
    start = time.perf_counter()
    open_it()
    blocks.append((time.perf_counter() - start) * 1000)
    incubation = ui.engine.incubationController()
    quiet = 0
    while quiet < QUIET_ROUNDS and time.perf_counter() - start < 30:
        before = time.perf_counter()
        QCoreApplication.processEvents()
        blocks.append((time.perf_counter() - before) * 1000)
        building = incubation is not None and incubation.incubatingObjectCount() > 0
        quiet = 0 if building else quiet + 1
    items = sum(1 for _ in ui.all_items())
    print(f"\nOPEN {label}: total {sum(blocks):.0f} ms, longest block {max(blocks):.0f} ms, items {items}")


@pytest.mark.looptime(False)
def test_opening(ui: Ui):
    tell(ui, snapshot((0, 1, None)))
    for page in ("channels", "states", "settings", "slots"):
        opening(ui, lambda page=page: ui.app.showPage(page), "page " + page)
    ui.app.showPage("channels")
    ui.settle()
    for key in (("channel", "browser"), ("pool", "devices"), ("pool", "auto"), ("pool", "apps"), ("pool", "people")):
        opening(ui, lambda key=key: ui.app.channels.select(key), "form " + key[1])  # pyright: ignore[reportAttributeAccessIssue]
    ui.app.showPage("settings")
    ui.settle()
    for name in SETTINGS_NAV:
        opening(ui, lambda name=name: ui.app.settings.showSection(name), "section " + name)  # pyright: ignore[reportAttributeAccessIssue]
