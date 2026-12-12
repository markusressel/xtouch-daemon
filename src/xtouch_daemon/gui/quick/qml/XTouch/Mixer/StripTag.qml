// The number of the strip of the control surface that shows a row, on a tag in the color of that strip's LCD.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Rectangle {
    id: tag
    property int number: 0
    property string hue: "white"

    objectName: "tag"
    implicitWidth: Theme.size.mixerTagWidth
    implicitHeight: Theme.size.mixerTagHeight
    radius: Theme.radius.small
    opacity: number > 0 ? 1 : 0
    color: Theme.lcd[hue] !== undefined && hue !== "off" ? Theme.lcd[hue] : Theme.hardware.tag
    Behavior on color { ColorFade {} }
    Behavior on opacity { NumberFade {} }

    Label {
        anchors.centerIn: parent
        text: tag.number > 0 ? tag.number : ""
        font.pointSize: Theme.fontSize.caption
        font.bold: true
        color: Theme.hardware.lcd_text
    }
    HoverHandler { id: hover; enabled: tag.number > 0 }
    ToolTip.visible: hover.hovered
    ToolTip.text: "Strip " + tag.number + " of the control surface shows it"
    ToolTip.delay: Theme.tipDelay
}
