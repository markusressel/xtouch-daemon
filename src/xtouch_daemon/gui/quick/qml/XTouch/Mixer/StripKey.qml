// A button of a strip, as on the device: gray rubber with a hint of its LED color (`led`), lit in that color while
// `lit`. `text` is printed on it, `tip` says what it does. A button that opens a choice (`menu`) has a chevron.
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
    property bool menu: false

    implicitHeight: Theme.size.mixerKeyHeight
    implicitWidth: label.implicitWidth + 2 * Theme.space.m + (menu ? Theme.space.m : 0)
    leftPadding: Theme.space.s
    rightPadding: menu ? Theme.space.l + Theme.space.xs : Theme.space.s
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
            // unlit, the color of its LED shows enough to tell Mute from Select from a choice
            color: key.lit ? key.led : Qt.tint(Theme.hardware.key, Theme.tint(key.led, Theme.wash.hover))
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
    // the chevron of a button that opens a choice
    Text {
        visible: key.menu
        anchors.right: parent.right
        anchors.rightMargin: Theme.space.s
        anchors.verticalCenter: parent.verticalCenter
        text: "▾"
        font: key.face
        color: label.color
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
