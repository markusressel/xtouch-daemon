// A button of a strip, as on the device: gray rubber with a hint of its LED color (`led`), lit in that color while
// `lit`. `text` is printed on it, `tip` says what it does.
import QtQuick
import QtQuick.Controls
import QtQuick.Templates as T
import XTouch
import XTouch.Controls

T.AbstractButton {
    id: key
    property color led: Theme.hardware.select
    property bool lit: false
    property string tip: ""
    property font face

    implicitHeight: Theme.size.mixerKeyHeight
    implicitWidth: label.implicitWidth + 2 * Theme.space.s
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    opacity: enabled ? 1 : Theme.disabledOpacity
    Accessible.name: tip !== "" ? tip : text

    background: Item {
        // the light of a lit LED around the button
        Rectangle {
            anchors.fill: parent
            anchors.margins: -Theme.space.xxs
            radius: Theme.radius.small + Theme.space.xxs
            color: "transparent"
            border.width: Theme.space.xxs
            border.color: Theme.tint(key.led, key.lit ? Theme.wash.outline : 0)
            Behavior on border.color { ColorFade {} }
        }
        Rectangle {
            anchors.fill: parent
            radius: Theme.radius.small
            color: key.lit ? key.led : Qt.tint(Theme.hardware.key, Theme.tint(key.led, Theme.wash.rest))
            border.width: 1
            border.color: Theme.hardware.strip_edge
            Behavior on color { ColorFade {} }
            // the hand on it
            Rectangle {
                anchors.fill: parent
                radius: parent.radius
                color: Theme.tint(Theme.hardware.print, key.down ? Theme.layer.press : key.hovered ? Theme.layer.hover : 0)
                Behavior on color { ColorFade {} }
            }
        }
    }
    contentItem: Text {
        id: label
        text: key.text
        font: key.face
        elide: Text.ElideRight
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        color: key.lit ? Theme.hardware.lcd_text : Theme.hardware.print
        Behavior on color { ColorFade {} }
    }

    ToolTip.visible: hovered && tip !== ""
    ToolTip.text: tip
    ToolTip.delay: Theme.tipDelay
}
