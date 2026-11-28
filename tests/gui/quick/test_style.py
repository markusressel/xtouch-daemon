"""Our style (`qml/XTouchStyle`): its controls as QML of their own, in a small window of the engine of the GUI."""

from PyQt6.QtCore import QUrl
from PyQt6.QtQml import QQmlComponent
from PyQt6.QtQuick import QQuickWindow

from tests.support.quick import Ui

COMBO = b"""
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    width: 400; height: 300; visible: true
    ComboBox { objectName: "combo"; width: 80; model: ["a", "a very long entry of the list"] }
}
"""


def host(ui: Ui, qml: bytes) -> Ui:
    component = QQmlComponent(ui.engine)
    component.setData(qml, QUrl("file:///style_host.qml"))
    window = component.create()
    assert isinstance(window, QQuickWindow), component.errors()
    ui.qtbot.waitExposed(window)
    return Ui(ui.qtbot, ui.app, ui.engine, window)


def test_the_list_of_a_combo_box_is_as_wide_as_its_widest_entry_and_follows_the_box(ui: Ui):
    # the entries take the width of the list: the list asks for their own widths, or it takes its own (a binding loop,
    # which `make_ui` fails), and never gets narrower again
    hosted = host(ui, COMBO)
    combo = hosted.item("combo")
    hosted.click("combo")
    entries = hosted.item("combo_list")
    hosted.settle()
    widest = entries.width()
    assert widest > combo.width()
    combo.setWidth(400)
    hosted.settle()
    assert widest < entries.width() < 400
    combo.setWidth(80)
    hosted.settle()
    assert entries.width() == widest
    hosted.window.close()
