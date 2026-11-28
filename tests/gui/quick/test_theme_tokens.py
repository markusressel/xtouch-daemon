"""The tokens of `Theme` for QML (`Theme.tone`, the alphas, the sizes) and the controls that use them."""

from typing import Any

import pytest
from PyQt6.QtCore import QObject, QPoint, QPointF, Qt, QUrl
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
    # a page or form that builds faster than this shows no placeholder; it holds with the motion off, too
    assert theme.placeholderDelay == 100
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


def test_the_sizes_and_the_focus_color_are_tokens(qapp: Any):
    theme = Theme(ThemeMode.DARK)
    size: dict[str, int] = theme.size  # pyright: ignore[reportAssignmentType]
    assert size["checkBox"] == 18
    assert size["switchKnobPressed"] > size["switchKnob"]
    assert theme.space["xxs"] == 2  # pyright: ignore[reportIndexIssue]
    for mode in ThemeMode:
        assert Theme(mode).colors["focus"] == QColor(THEMES[mode].focus)  # pyright: ignore[reportIndexIssue]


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


def test_the_focus_ring_of_a_box_that_is_on_differs_from_its_fill(ui: Ui):
    window = controls(ui)
    colors = THEMES[ThemeMode.DARK]
    window.requestActivate()
    ui.qtbot.waitUntil(window.isActive, timeout=2000)
    item(window, "check").forceActiveFocus(Qt.FocusReason.TabFocusReason)
    assert window.property("ringWidth") == 2
    assert window.property("ringOn") == QColor(colors.on_accent)
    assert window.property("ringOn") != window.property("fillOn")
    item(window, "unchecked").forceActiveFocus(Qt.FocusReason.TabFocusReason)
    assert window.property("ringOff") == QColor(colors.focus)
    window.close()


def test_segmented_is_a_segment_group_with_named_buttons_and_hidden_ones_grow_away(ui: Ui):
    window = controls(ui)
    first, second = item(window, "kind_a"), item(window, "kind_b")
    assert first.property("checked") is True
    assert first.isVisible()
    assert not second.isVisible()
    assert second.width() == 0
    assert item(window, "thumb").isVisible()
    window.close()


def test_a_card_knows_when_it_is_hovered(ui: Ui):
    window = controls(ui)
    card = item(window, "card")
    assert card.property("hovered") is False
    point = card.mapToScene(QPointF(10, 10)).toPoint()
    QTest.mouseMove(window, point + QPoint(1, 0))  # pyright: ignore[reportCallIssue, reportArgumentType]
    QTest.mouseMove(window, point)  # pyright: ignore[reportCallIssue, reportArgumentType]
    ui.qtbot.waitUntil(lambda: card.property("hovered") is True, timeout=2000)
    window.close()


def test_fade_text_bold_is_its_font_bold_and_help_text_can_be_rich(ui: Ui):
    window = controls(ui)
    assert window.property("fadeBold") is True
    assert window.property("helpFormat") == 4  # Text.StyledText
    assert window.property("helpRichFormat") == 1  # Text.RichText
    window.close()


def test_an_icon_button_keeps_the_color_of_the_style_unless_it_gets_one(ui: Ui):
    window = controls(ui)
    assert window.property("plainIcon") != QColor("#ff0000")
    assert window.property("coloredIcon") == QColor("#ff0000")
    window.close()
