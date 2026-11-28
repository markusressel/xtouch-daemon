// A candidate in the path of the inspector (`1  games`), outlined as a button: the one picked is highlighted and its
// outline has the color of the channel (`picked`), the one the slot
// shows has a dot (a ring where the slot came to it and has nothing left). Not checkable: a click only asks the
// backend to pick it, and `picked` follows what the backend says. `tip` is the tooltip.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

AbstractButton {
    id: crumb
    // "dot", "ring" or "" for none
    property string mark: ""
    property bool picked: false
    property string tip: ""
    readonly property color hue: Theme.colors.channel

    padding: Theme.space.xs
    horizontalPadding: Theme.space.s
    focusPolicy: Qt.NoFocus
    hoverEnabled: true
    implicitWidth: contentItem.implicitWidth + leftPadding + rightPadding
    implicitHeight: Math.max(Theme.controlHeight, contentItem.implicitHeight + topPadding + bottomPadding)
    ToolTip.visible: hovered && tip !== ""
    ToolTip.text: tip

    contentItem: Row {
        spacing: Theme.space.xs
        // the room of the dot: it opens and closes as the mark comes and goes
        Item {
            anchors.verticalCenter: parent.verticalCenter
            width: crumb.mark !== "" ? Theme.dot.medium : 0
            height: Theme.dot.medium
            clip: true
            Behavior on width { ResizeAnimation {} }
            Dot {
                anchors.centerIn: parent
                size: Theme.dot.medium
                on: crumb.mark !== "ring"
                hue: crumb.hue
                opacity: crumb.mark !== "" ? 1 : 0
                Behavior on opacity { NumberFade {} }
            }
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: crumb.text
            color: crumb.hue
            font.pointSize: Theme.fontSize.body
            font.bold: crumb.picked
        }
    }

    background: Rectangle {
        radius: Theme.radius.medium
        border.width: 1
        border.color: crumb.picked ? crumb.hue : Theme.colors.control_border
        Behavior on border.color { ColorFade {} }
        color: crumb.down ? Theme.tint(Theme.colors.text, Theme.layer.press)
            : crumb.picked ? Theme.colors.accent_tint
            : crumb.hovered ? Theme.tint(Theme.colors.text, Theme.layer.hover) : "transparent"
        Behavior on color { ColorFade {} }
    }
}
