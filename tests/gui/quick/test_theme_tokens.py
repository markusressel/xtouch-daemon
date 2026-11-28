"""The tokens of `Theme` for QML (`Theme.tone`, the alphas, the sizes) and the controls that use them."""

from typing import Any

import pytest
from PyQt6.QtCore import QObject, QPoint, QUrl
from PyQt6.QtGui import QColor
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


def test_the_tokens_have_the_values_of_the_design(qapp: Any):
    theme = Theme(ThemeMode.DARK)
    assert theme.layer == {"hover": 0.08, "press": 0.16}
    wash: dict[str, float] = theme.wash  # pyright: ignore[reportAssignmentType]
    assert 0 < wash["rest"] < wash["hover"] < wash["press"] < 1
    assert theme.iconSize == {"small": 14, "medium": 16, "large": 18, "xlarge": 22}
    assert theme.dot == {"small": 8, "medium": 10}
    assert theme.tipDelay == 400
    assert theme.tipDelayLong > theme.tipDelay
    assert theme.colors["scrim"].alphaF() == pytest.approx(0.3, abs=0.01)  # pyright: ignore[reportIndexIssue]


def test_a_tone_is_the_color_of_its_name_and_unknown_ones_are_neutral(ui: Ui):
    window = host(ui)
    colors = THEMES[ThemeMode.DARK]
    expected = [colors.tone_good, colors.tone_warn, colors.tone_bad, colors.tone_neutral, colors.accent]
    expected += [colors.tone_neutral, colors.tone_neutral]
    assert [QColor(c) for c in window.property("tones").split(",")] == [QColor(c) for c in expected]
    window.close()


def test_an_icon_is_hidden_without_a_name_and_has_its_size(ui: Ui):
    window = host(ui)
    shown = window.findChild(QQuickItem, "icon_set")
    hidden = window.findChild(QQuickItem, "icon_none")
    assert shown is not None
    assert hidden is not None
    assert shown.isVisible()
    assert (shown.width(), shown.height()) == (18, 18)
    assert not hidden.isVisible()
    window.close()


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
