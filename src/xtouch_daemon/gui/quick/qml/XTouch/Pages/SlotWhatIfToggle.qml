// A state, or the presence of a channel or pool, in the what-ifs: a node says which it is in the what-if, a frame in the
// accent that it differs from reality. A click turns it the other way. `row` is a row of `slots.whatIfGroups` of the
// kind `toggle`.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

AbstractButton {
    id: button
    required property var row
    required property QtObject slots

    objectName: "what_if_" + row.name
    text: row.name
    hoverEnabled: true
    leftPadding: Theme.space.s
    rightPadding: Theme.space.s
    implicitWidth: content.implicitWidth + leftPadding + rightPadding
    implicitHeight: Theme.controlHeight
    ToolTip.visible: hovered
    ToolTip.text: row.tip
    onClicked: button.slots.whatIfToggle(row.name, row.flip)

    contentItem: Row {
        id: content
        spacing: Theme.space.xs
        Dot {
            objectName: "node"
            anchors.verticalCenter: parent.verticalCenter
            size: Theme.dot.medium
            ringWidth: Theme.focusWidth
            on: button.row.lit
            hue: Theme.colors.tone_good
            offHue: Theme.colors.text_muted
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: button.text
            color: Theme.colors.text
            font.pointSize: Theme.fontSize.body
        }
    }
    background: Rectangle {
        radius: Theme.radius.medium
        color: button.down ? Theme.tint(Theme.colors.text, Theme.layer.press)
            : button.hovered ? Theme.tint(Theme.colors.text, Theme.layer.hover) : Theme.colors.raised
        border.width: button.row.checked || button.visualFocus ? Theme.focusWidth : 1
        border.color: button.row.checked || button.visualFocus ? Theme.colors.accent : Theme.colors.control_border
        Behavior on color { ColorFade {} }
        Behavior on border.color { ColorFade {} }
    }
}
