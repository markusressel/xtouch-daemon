"""The tokens of `Theme` for QML (`Theme.tone`, the alphas, the sizes) and the controls that use them."""

from typing import Any

from PyQt6.QtCore import QObject, QPoint, QUrl
from PyQt6.QtQml import QQmlComponent
from PyQt6.QtQuick import QQuickItem, QQuickWindow
from PyQt6.QtTest import QTest

from tests.support.quick import Ui
from xtouch_daemon.gui.domain.tokens import THEMES, ThemeMode
from xtouch_daemon.gui.quick.theme import Theme

HOST = b"""
import QtQuick
import XTouch
import XTouch.Controls
Window {
    width: 300; height: 200; visible: true
    property alias groupItem: groupBox
    property string tones: ["good", "warn", "bad", "neutral", "accent", "", "unknown"]
        .map(name => Theme.tone(name)).join(",")
    Item {
        id: groupBox
        objectName: "group"
        property int tipsOver: 0
        anchors.fill: parent
        Loader {
            id: loader
            objectName: "loader"
            anchors.fill: parent
            sourceComponent: HoverTip { text: "A tip"; group: groupBox }
        }
    }
    Icon { objectName: "icon_set"; name: "plus"; size: Theme.iconSize.large }
    Icon { objectName: "icon_none" }
}
"""


def host(ui: Ui) -> QQuickWindow:
    component = QQmlComponent(ui.engine)
    component.setData(HOST, QUrl("file:///theme_tokens.qml"))
    window = component.create()
    assert isinstance(window, QQuickWindow), component.errors()
    ui.qtbot.waitExposed(window)
    return window


def test_a_tip_that_goes_while_hovered_gives_its_count_back(ui: Ui):
    window = host(ui)
    group = window.findChild(QObject, "group")
    assert group is not None
    loader = window.findChild(QQuickItem, "loader")
    assert loader is not None
    QTest.mouseMove(window, QPoint(150, 100))  # pyright: ignore[reportCallIssue, reportArgumentType]
    ui.qtbot.waitUntil(lambda: group.property("tipsOver") == 1, timeout=2000)
    loader.setProperty("active", False)
    ui.qtbot.waitUntil(lambda: group.property("tipsOver") == 0, timeout=2000)
    window.close()


def test_markup_names_theme_colors_and_styles_its_links(qapp: Any):
    theme = Theme(ThemeMode.DARK)
    colors = THEMES[ThemeMode.DARK]
    assert theme.resolveMarkup("<b>@channel</b> and @nothing") == f"<b>{colors.channel}</b> and @nothing"
    assert theme.resolveMarkup('<a href="x">') == f'<a style="color: {colors.accent}" href="x">'
    assert theme.resolveMarkup("@scrim") == colors.scrim


CONTROLS = b"""
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
Window {
    width: 400; height: 300; visible: true
    property color ringOn: check.indicator.border.color
    property color fillOn: check.indicator.color
    property real ringWidth: check.indicator.border.width
    property color ringOff: unchecked.indicator.border.color
    property bool fadeBold: fade.font.bold
    property int helpFormat: help.textFormat
    property int helpRichFormat: helpRich.textFormat
    property color plainIcon: plain.icon.color
    property color coloredIcon: colored.icon.color
    Column {
        CheckBox { id: check; objectName: "check"; text: "On"; checked: true }
        CheckBox { id: unchecked; objectName: "unchecked"; text: "Off" }
        Segmented {
            objectName: "kind"
            items: [{value: "a", text: "A", checked: true}, {value: "b", text: "B", checked: false, visible: false}]
        }
        Card { objectName: "card"; width: 100; Item { implicitHeight: 40 } }
        FadeText { id: fade; text: "x"; bold: true }
        HelpText { id: help; text: "x" }
        HelpText { id: helpRich; text: "x"; rich: true }
        IconButton { id: plain; iconName: "plus"; tip: "Add" }
        IconButton { id: colored; iconName: "plus"; tip: "Add"; iconColor: "#ff0000" }
    }
}
"""


def controls(ui: Ui) -> QQuickWindow:
    component = QQmlComponent(ui.engine)
    component.setData(CONTROLS, QUrl("file:///controls.qml"))
    window = component.create()
    assert isinstance(window, QQuickWindow), component.errors()
    ui.qtbot.waitExposed(window)
    return window


def item(window: QQuickWindow, name: str) -> QQuickItem:
    """An item by its name, also those a Repeater made (they are children of items, not of objects)."""
    stack = [window.contentItem()]
    while stack:
        current = stack.pop()
        if current is not None and current.objectName() == name:
            return current
        stack.extend(current.childItems() if current is not None else [])
    raise AssertionError(name)


def test_only_a_color_too_pale_for_the_light_surface_gets_an_outline(qapp: Any):
    light, dark = Theme(ThemeMode.LIGHT).lcdEdge, Theme(ThemeMode.DARK).lcdEdge

    assert {name for name, edge in light.items() if edge.alpha() > 0} == {"white", "yellow"}
    assert light["white"].name() == THEMES[ThemeMode.LIGHT].pale_edge
    assert not any(edge.alpha() for edge in dark.values())  # the dark theme stays as it is
