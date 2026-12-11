// The LCD of a strip, as on the device: two lines of characters on a backlight in the color of its channel (`hue`, a
// name of `Theme.lcd`), dim while the strip is idle (`lit`), in a dark bezel. A lit LCD glows a little around it.
import QtQuick
import XTouch
import XTouch.Controls

Item {
    id: lcd
    property string hue: "white"
    property bool lit: true
    property string upper: ""
    property string lower: ""
    property font font
    // one line only: the compact strip, or a tile that is small
    property bool oneLine: false

    readonly property color backlight: Theme.lcd[hue] !== undefined ? Theme.lcd[hue] : Theme.lcd.white
    readonly property bool dark: hue === "off"

    implicitHeight: Theme.size.mixerLcdHeight

    // the light around a lit LCD
    Rectangle {
        anchors.fill: bezel
        anchors.margins: -Theme.space.xxs
        radius: Theme.radius.medium
        color: "transparent"
        border.width: Theme.space.xxs
        border.color: Theme.tint(lcd.backlight, lcd.lit && !lcd.dark ? Theme.wash.hover : 0)
        Behavior on border.color { ColorFade {} }
    }
    Rectangle {
        id: bezel
        anchors.fill: parent
        radius: Theme.radius.small
        color: Theme.hardware.lcd_bezel

        Rectangle {
            id: glass
            anchors.fill: parent
            anchors.margins: Theme.space.xxs
            radius: Theme.radius.small - 1
            // dimmed, the backlight shines through the dark panel a little
            color: lcd.dark ? Theme.lcd.off : lcd.lit ? lcd.backlight : Qt.tint(Theme.lcd.off, Theme.tint(lcd.backlight, Theme.wash.press))
            Behavior on color { ColorFade {} }
            clip: true

            Column {
                anchors.verticalCenter: parent.verticalCenter
                x: Theme.space.xs
                width: parent.width - 2 * Theme.space.xs
                spacing: 0
                Repeater {
                    model: lcd.oneLine ? [lcd.upper] : [lcd.upper, lcd.lower]
                    Text {
                        required property string modelData
                        width: parent.width
                        text: modelData
                        font: lcd.font
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignHCenter
                        color: lcd.dark || !lcd.lit ? Theme.hardware.lcd_text_off : Theme.hardware.lcd_text
                        Behavior on color { ColorFade {} }
                    }
                }
            }
        }
    }
}
