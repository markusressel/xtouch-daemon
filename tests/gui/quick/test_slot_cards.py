"""The cards of the page Slots in Qt Quick: keyed rows, moving them, the wheel, the keyboard."""

from typing import Any

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QGuiApplication, QWheelEvent

from tests.gui.quick.conftest import MakeUi
from tests.gui.quick.slots_helpers import click_row, model_rows, page, polish, press, snapshot, tell, texts
from tests.support.quick import MOUSE, Ui
from xtouch_daemon.gui.domain.slot_stacks import Row
from xtouch_daemon.gui.domain.tokens import Motion
from xtouch_daemon.gui.quick.pages.slots_cards import MovableRows, added, inserted, moved, removed
from xtouch_daemon.slots.model import AUTO


def keys(model: MovableRows) -> list[str]:
    return [key for key, _ in model.rows]


def test_rows_move_by_key_without_rebuilding():
    model = MovableRows()
    model.show([("a", {"v": 1}), ("b", {"v": 2}), ("c", {"v": 3})])
    moved: list[tuple[int, int]] = []
    model.rowsMoved.connect(lambda _p, first, _l, _d, row: moved.append((first, row)))
    assert model.move(0, 2)
    assert keys(model) == ["b", "c", "a"]
    assert moved == [(0, 3)]
    assert not model.move(1, 1)
    assert not model.move(0, 3)
    assert not model.move(-1, 0)
    assert model.move(2, 0)
    assert keys(model) == ["a", "b", "c"]


def test_a_state_change_updates_rows_in_place(ui: Ui):
    slots = page(ui)
    tell(ui, snapshot((0, 1, None)))
    model = slots.cards[1].model
    before = keys(model)
    changes: list[Any] = []
    model.rowsInserted.connect(lambda *args: changes.append(args))
    model.rowsRemoved.connect(lambda *args: changes.append(args))
    tell(ui, snapshot((1, 0, None), pick="gaming"))
    assert keys(model) == before
    assert changes == []


def test_the_rail_ends_in_the_end_row(ui: Ui):
    ui.app.editor.document.set(("slots", "3"), ["browser if call"])
    ui.app.editor.edited()
    ui.settle()
    rows = model_rows(page(ui).cards[2].model)
    assert rows[-1]["end"]
    assert [row["last"] for row in rows].count(True) == 1


def test_the_wheel_scrolls_at_the_speed_of_the_desktop(ui: Ui):
    # low, so the cards scroll, with room for the window Device and its header above them
    ui.window.resize(1000, 330)
    polish(ui)
    scroll = ui.item("cards")
    notch = QGuiApplication.styleHints().wheelScrollLines() * 20  # pyright: ignore[reportOptionalMemberAccess]
    assert scroll.property("notch") == notch
    assert scroll.property("maxY") > 3 * notch
    center = ui.center(scroll)
    for _ in range(2):
        event = QWheelEvent(
            QPointF(center),
            QPointF(ui.window.mapToGlobal(center)),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QGuiApplication.sendEvent(ui.window, event)
    ui.settle()
    assert scroll.property("contentY") == 2 * notch


def test_ctrl_down_and_up_move_the_candidate_picked(ui: Ui):
    slots = page(ui)
    doc = ui.app.editor.document
    doc.set(("slots", "3"), ["a", "b if call", "c"])
    ui.app.editor.edited()
    polish(ui)
    click_row(ui, 3, 0)
    ui.focus("list_3")
    ui.key(Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
    assert doc.get(("slots", "3")) == ["b if call", "a", "c"]
    assert slots.candidate == 1
    ui.key(Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
    assert doc.get(("slots", "3")) == ["a", "b if call", "c"]
    assert slots.candidate == 0
    ui.key(Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
    assert slots.candidate == 0


def test_a_drag_reorders_the_candidates(ui: Ui):
    doc = ui.app.editor.document
    doc.set(("slots", "3"), ["a", "b", "c"])
    ui.app.editor.edited()
    polish(ui)
    ui.bring_into_view(ui.item("row_3_2"))
    start = ui.center(ui.item("row_3_0"))
    end = ui.center(ui.item("row_3_2")) + QPoint(0, 10)
    ui.qtbot.mousePress(ui.window, Qt.MouseButton.LeftButton, pos=start)
    for step in range(1, 11):
        ui.qtbot.mouseMove(ui.window, start + (end - start) * step / 10)
        ui.settle()
    ui.qtbot.mouseRelease(ui.window, Qt.MouseButton.LeftButton, pos=end)
    ui.settle()
    assert doc.get(("slots", "3")) == ["b", "c", "a"]
    assert texts(ui, 3)[2].endswith("a")


def test_a_click_below_the_cards_picks_nothing(ui: Ui):
    slots = page(ui)
    press(ui, "row_1_0")
    assert slots.slot == 1
    ui.window.resize(1000, 4000)
    polish(ui)
    press(ui, "below_cards")
    assert slots.slot == 0


def test_a_card_under_the_mouse_shows_its_line_at_once(ui: Ui):
    page(ui)
    tell(ui, snapshot((0, 1, None)))
    polish(ui)
    card = ui.item("card_2")
    line = next(child for child in card.childItems() if child.objectName() == "hoverLine")
    assert not line.isVisible()
    MOUSE.mouseMove(ui.window, ui.center(card))
    ui.settle()
    # no fade: the line is there, the border of the card stays as it was
    assert line.isVisible()
    MOUSE.mouseMove(ui.window, QPoint(1, 1))
    ui.settle()
    assert not line.isVisible()


def test_the_scroll_bar_shows_while_there_is_more_to_scroll_to(ui: Ui):
    page(ui)
    tell(ui, snapshot((0, 1, None)))
    ui.window.resize(1000, 300)
    polish(ui)
    handles = [item for item in ui.all_items() if item.objectName() == "handle"]
    cards = ui.item("cards")
    # the bar of the cards: the cards move by the wheel only, so the bar is never `active`; it shows all the same
    shown = [handle for handle in handles if handle.parentItem().parentItem() is cards]
    assert shown
    assert shown[0].opacity() > 0
    ui.window.resize(1000, 4000)
    polish(ui)
    assert shown[0].opacity() == 0


def test_the_operations_on_a_stack_give_the_new_stack_and_what_to_pick():
    stack = [Row("a"), Row("b"), Row("c")]
    assert added(stack) == ([*stack, Row(AUTO)], 3)
    assert removed(stack, 1) == ([Row("a"), Row("c")], 1)
    # the last one goes, and the pick stays in the stack
    assert removed(stack, 2) == ([Row("a"), Row("b")], 1)
    assert removed([Row("a")], 0) == ([], None)
    assert moved(stack, 0, 2) == [Row("b"), Row("c"), Row("a")]
    assert moved(stack, 1, 1) is None
    assert moved(stack, 0, 3) is None
    assert moved(stack, -1, 0) is None
    assert inserted(stack, [Row("x"), Row("y")], 0) == ([Row("a"), Row("x"), Row("y"), Row("b"), Row("c")], 1)
    assert inserted(stack, [Row("x")], None) == ([*stack, Row("x")], 3)


def test_up_and_down_pick_the_row_above_and_under_within_the_card(ui: Ui):
    slots = page(ui)
    slots.pickRow(2, 0)
    slots.pickStep(2, -1)
    assert slots.candidate == 0
    slots.pickStep(2, 1)
    assert slots.candidate == 1
    # the end of the rail is the last row, and the keys stop there
    slots.pickStep(2, 1)
    assert (slots.candidate, slots.end) == (-1, True)
    slots.pickStep(2, 1)
    assert (slots.candidate, slots.end) == (-1, True)
    # no row picked in the card: nothing moves
    slots.pickSlot(2)
    slots.pickStep(2, 1)
    assert slots.candidate == -1
    slots.pickStep(9, 1)
    assert slots.slot == 2


def test_a_row_is_dimmed_by_its_state_as_the_backend_says(ui: Ui):
    tell(ui, snapshot((0, 1, None)))
    rows = model_rows(page(ui).cards[1].rows)
    assert [(row["state"], row["dim"]) for row in rows] == [("passed", 0.55), ("shown", 1.0), ("unreached", 0.4)]


def test_a_card_grows_with_its_list_and_not_after_it(make_ui: MakeUi, monkeypatch: pytest.MonkeyPatch):
    """The list animates its height and the card follows it: an animation of its own would run after the list's."""
    monkeypatch.setattr(Motion, "enabled", True)
    ui = make_ui()
    card, rows = ui.item("card_1"), ui.item("list_1")
    # the page was built over several frames: its lists still grow to their rows at first
    ui.wait_until(lambda: rows.height() == rows.property("contentHeight"))
    before = rows.property("contentHeight")
    page(ui).add(1)
    ui.wait_until(lambda: rows.property("contentHeight") > before)
    # the moment the list is as high as its rows, the card is as high as the list
    ui.wait_until(lambda: rows.height() == rows.property("contentHeight"))
    assert card.height() == card.implicitHeight()


def test_a_narrow_card_cuts_the_text_of_its_chips_and_keeps_them_inside(ui: Ui):
    tell(ui, snapshot((0, 1, None)))
    ui.app.showPage("slots")
    ui.window.setWidth(640)
    ui.settle()
    card = ui.item("card_2")
    right = card.mapToScene(QPointF(card.width(), 0)).x()
    parts = [
        item
        for item in ui.all_items()
        if item.objectName() in ("chip", "shows", "nothing") and item.isVisible() and card.isAncestorOf(item)
    ]
    assert parts
    for item in parts:
        assert item.mapToScene(QPointF(item.width(), 0)).x() <= right
    assert any(item.width() < item.implicitWidth() for item in parts)


def test_a_card_with_room_cuts_no_chip(ui: Ui):
    # a layout rounds the width it gives down to whole pixels: a chip asks for whole pixels, or its text is cut
    tell(ui, snapshot((0, 0, None)))
    ui.app.editor.document.set(("slots", "2"), [{"show": "browser", "when": "call"}, "apps", "people"])
    ui.app.editor.edited()
    ui.app.showPage("slots")
    ui.settle()
    card = ui.item("card_2")
    chips = [
        item
        for item in ui.all_items()
        if item.objectName() in ("chip", "shows") and item.isVisible() and card.isAncestorOf(item)
    ]
    assert "apps" in [chip.property("text") for chip in chips]
    for chip in chips:
        assert chip.width() >= chip.implicitWidth()
