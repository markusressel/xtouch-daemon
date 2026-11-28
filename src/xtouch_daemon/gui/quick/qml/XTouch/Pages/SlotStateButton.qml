// A state in the bar: a dot (on or off, none until the daemon tells it), its label and what overrides it. A click
// opens its popover. `tip` is the tooltip.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

AbstractButton {
    id: button
    // whether the daemon tells the state; the dot shows only then
    property bool known: false
    // whether the state holds
    property bool lit: false
    property string tip: ""
    readonly property color hue: Theme.colors.state

    leftPadding: Theme.space.s
    rightPadding: Theme.space.s
    topPadding: 2
    bottomPadding: 2
    spacing: Theme.space.xs
    hoverEnabled: true
    implicitWidth: contentItem.implicitWidth + leftPadding + rightPadding
    implicitHeight: Math.max(Theme.controlHeight, contentItem.implicitHeight + topPadding + bottomPadding)
    ToolTip.visible: hovered && tip !== ""
    ToolTip.text: tip

    contentItem: Row {
        spacing: button.spacing
        Dot {
            anchors.verticalCenter: parent.verticalCenter
            visible: button.known
            on: button.lit
            hue: button.hue
            size: Theme.dot.medium
        }
        FadeText {
            anchors.verticalCenter: parent.verticalCenter
            text: button.text
            color: button.hue
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: "▾"
            color: button.hue
            font.pointSize: Theme.fontSize.caption
        }
    }

    background: Rectangle {
        radius: Theme.radius.medium
        color: Theme.tint(button.hue, button.down ? Theme.wash.press : button.hovered ? Theme.wash.hover : Theme.wash.rest)
        border.width: button.visualFocus ? Theme.focusWidth : 1
        border.color: button.visualFocus ? Theme.colors.accent : Theme.tint(button.hue, Theme.wash.outline)
        Behavior on color { ColorFade {} }
    }
}
