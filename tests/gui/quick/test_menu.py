"""The menus of the window in Qt Quick: their entries, keys and states, and the keys of the window."""

from typing import Any

from PyQt6.QtCore import QObject, QPointF, Qt
from PyQt6.QtQuick import QQuickItem
from PyQt6.QtTest import QTest

from tests.support.dialogs import FakeDialogs
from tests.support.quick import Ui

CTRL = Qt.KeyboardModifier.ControlModifier
KEYS: Any = QTest
"""QTest, untyped: the stubs of PyQt6 type its static functions as methods."""


def menu_of(ui: Ui, name: str) -> QObject:
    for item in ui.all_items():
        for child in item.children():
            if child.objectName() == name:
                return child
    raise AssertionError(f"no menu named {name!r}")


def opened(ui: Ui, name: str) -> bool:
    return menu_of(ui, name).property("opened") is True


def open_title(ui: Ui, name: str) -> None:
    """Clicks the title of a menu and waits until the menu is open (its entries take clicks then)."""
    ui.click(f"menubar_{name}")
    ui.wait_until(lambda: opened(ui, f"menu_{name}"))
    # a popup takes clicks once it was laid out for a frame
    ui.grab()


def submenu_item(ui: Ui, text: str) -> QQuickItem:
    """The entry of a menu that opens the submenu `text` (made by the menu, it has no name)."""
    return next(
        item for item in ui.all_items() if item.property("subMenu") is not None and item.property("text") == text
    )


def press(ui: Ui, key: Qt.Key, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
    """A key as a user types it: through the shortcuts of the window too."""
    KEYS.keyClick(ui.window, key, modifiers)
    ui.settle()


def edit(ui: Ui) -> None:
    ui.app.editor.document.set(("behavior", "max_volume"), 110)
    ui.app.editor.edited()
    ui.settle()


def test_a_menu_opens_inside_the_window_and_a_click_picks(ui: Ui):
    edit(ui)

    open_title(ui, "file")
    assert opened(ui, "menu_file")
    assert ui.shows("menu_save")
    # inside the window: no popup window (the fixture `no_popups` fails a test that has one)
    assert ui.item("menu_save").mapToScene(QPointF(0, 0)).y() > 0
    assert ui.item("menu_save").property("shortcutText") == "Ctrl+S"

    ui.click("menu_save")

    assert not opened(ui, "menu_file")
    assert not ui.app.editor.document.modified


def test_the_mouse_on_another_title_switches_menus_and_a_click_on_the_open_one_closes_it(ui: Ui):
    open_title(ui, "file")
    assert opened(ui, "menu_file")

    center = ui.center(ui.item("menubar_view"))
    KEYS.mouseMove(ui.window, center)
    ui.settle()
    ui.wait_until(lambda: opened(ui, "menu_view"))
    assert not opened(ui, "menu_file")

    ui.click("menubar_view")
    assert not opened(ui, "menu_view")


def test_alt_and_a_letter_open_a_menu_and_the_arrows_go_on_to_the_next(ui: Ui):
    press(ui, Qt.Key.Key_F, Qt.KeyboardModifier.AltModifier)
    assert opened(ui, "menu_file")

    press(ui, Qt.Key.Key_Right)
    assert opened(ui, "menu_edit")
    assert not opened(ui, "menu_file")
    press(ui, Qt.Key.Key_Left)
    press(ui, Qt.Key.Key_Left)
    # round the end
    assert opened(ui, "menu_help")
    press(ui, Qt.Key.Key_Escape)
    assert not opened(ui, "menu_help")


def test_keys_move_through_a_menu_and_enter_does_the_entry(ui: Ui):
    edit(ui)
    press(ui, Qt.Key.Key_F, Qt.KeyboardModifier.AltModifier)

    # the first entry is the one the keys start on
    press(ui, Qt.Key.Key_Return)

    assert not opened(ui, "menu_file")
    assert not ui.app.editor.document.modified


def test_undo_goes_to_the_document_also_while_a_field_has_the_focus(ui: Ui):
    """The field would undo its own text: the document's undo is what the keys are for."""
    edit(ui)
    ui.focus("log_search")
    assert ui.item("log_search").property("activeFocus") is True
    ui.app.shell._panels.log_panel.setShown(True)  # pyright: ignore[reportPrivateUsage]
    ui.focus("log_search")
    ui.type("abc")

    press(ui, Qt.Key.Key_Z, CTRL)

    assert ui.app.editor.document.get(("behavior", "max_volume")) == 120
    assert ui.item("log_search").property("text") == "abc"


def test_the_entries_of_a_list_go_to_the_page_that_has_the_focus(ui: Ui):
    seen: list[str] = []
    page = ui.app.slots
    page.edit = seen.append  # pyright: ignore[reportAttributeAccessIssue]
    page.property = lambda name: ["copy", "remove"] if name == "editable" else QObject.property(page, name)  # pyright: ignore[reportAttributeAccessIssue]
    ui.app.shell._page_changed()
    ui.settle()

    open_title(ui, "edit")
    assert ui.item("menu_copy").isEnabled()
    assert not ui.item("menu_cut").isEnabled()
    ui.click("menu_copy")
    press(ui, Qt.Key.Key_Delete)
    # Cut is off: nothing happens
    press(ui, Qt.Key.Key_X, CTRL)

    assert seen == ["copy", "remove"]


def test_a_closing_window_with_a_menu_open_asks_all_the_same(ui: Ui, dialogs: FakeDialogs):
    edit(ui)
    open_title(ui, "file")

    ui.window.close()
    ui.settle()

    assert dialogs.shown == ["Save the changes before closing?"]


def test_about_opens_centered_on_the_window(ui: Ui):
    open_title(ui, "help")
    ui.click("menu_about")
    ui.wait_until(lambda: ui.shows("about_close"))

    assert ui.text("about_version").startswith("Version ")
    # the middle of the dialog is the middle of the window's content, wherever the menu was
    name = ui.item("about_name")
    middle = name.mapToScene(QPointF(name.width() / 2, 0))
    content = ui.window.contentItem()
    assert content is not None
    assert abs(middle.x() - content.width() / 2) <= 1

    ui.click("about_close")
    ui.wait_until(lambda: not ui.shows("about_close"))
