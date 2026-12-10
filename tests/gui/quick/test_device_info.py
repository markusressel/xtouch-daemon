"""The info bar under the strips: what its cells say (from a fake `SlotsState`) and that the window shows them."""

from PyQt6.QtCore import QPointF
from pytestqt.qtbot import QtBot

from tests.gui.quick.conftest import MakeUi
from tests.gui.quick.device_support import device_of, live_ui
from tests.support.gui import FakeLiveDaemon
from xtouch_daemon.gui.quick.device.info import info_cells
from xtouch_daemon.live.messages import HoldReason, HoldView, Pending, SlotsState, SlotView


def slots() -> SlotsState:
    paused = HoldView("app:Brave", True, (HoldReason("paused", "Brave"),))
    leaving = HoldView("app:Mpv", True, (), Pending(False, 90.0, 130.0))
    arriving = HoldView("game", False, (HoldReason("state", "gaming"),), Pending(True, 100.0, 104.0))
    views = (
        SlotView(1, 0, "browser", None, None, (), paused, "music"),
        SlotView(2, 0, "video", None, None, (), leaving),
        SlotView(3, 0, "game", None, None, (), arriving),
        SlotView(4, None, None, None, None, ()),
    )
    return SlotsState("default", None, views, (), {})


def test_cells_have_a_chip_a_timer_and_what_comes_then() -> None:
    cells = info_cells(slots(), 100.0)

    paused, leaving, arriving, nothing, *rest = cells
    assert (paused["icon"], paused["word"], paused["then"]) == ("pause", "paused", "then: music")
    assert not paused["timer"]
    assert paused["tip"] == "Brave paused"
    assert (leaving["timer"], leaving["towards"], leaving["leftText"]) == (True, False, "30 s")
    assert leaving["done"] == 0.25
    assert (arriving["timer"], arriving["towards"], arriving["word"]) == (True, True, "on")
    assert arriving["tip"] == "gaming on\nArrives in 4 s"
    assert not nothing["shown"]
    assert len(cells) == 8
    assert not any(cell["shown"] for cell in rest)


def test_the_bar_shows_a_cell_under_its_strip(qtbot: QtBot, make_ui: MakeUi, live_daemon: FakeLiveDaemon) -> None:
    ui = live_ui(make_ui, live_daemon, qtbot, slots=slots())
    device = device_of(ui)
    device.clock = lambda: 100.0
    device.refresh_info()
    ui.settle()

    assert ui.item("infoWord_0").property("text") == "paused"
    assert ui.item("infoThen_0").property("text") == "then: music"
    assert ui.item("infoSeconds_1").property("text") == "30 s"
    strip, cell = ui.item("strip_2"), ui.item("infoCell_2")
    assert cell.width() == strip.width()
    assert cell.mapToScene(QPointF(0, 0)).x() == strip.mapToScene(QPointF(0, 0)).x()

    ui.click("infoClick_1")
    assert device.selected == 1
