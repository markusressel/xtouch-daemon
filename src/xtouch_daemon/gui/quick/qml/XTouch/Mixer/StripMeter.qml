// The meter along a fader, as the 8 LEDs of the device lying down: `level` lights as many from the quiet end at the
// left, in the colors of `tones` (one per LED, `low`, `mid` or `high`: those of the virtual device), so the red clip
// LED is at the loud end. The LEDs step; they don't fade.
import QtQuick
import XTouch
import XTouch.Controls

Item {
    id: meter
    property int level: 0
    property var tones: []
    readonly property real pitch: (width - 2 * Theme.space.xxs + Theme.size.mixerLedGap) / Math.max(1, tones.length)

    implicitHeight: Theme.size.mixerLedHeight + 2 * Theme.space.xxs

    // the dark window the LEDs shine through, as on the device
    Rectangle {
        anchors.fill: parent
        radius: Theme.radius.small
        color: Theme.hardware.lcd_bezel
    }
    Repeater {
        model: meter.tones
        Rectangle {
            required property int index
            required property string modelData
            readonly property color hue: Theme.hardware["meter_" + modelData]
            x: Theme.space.xxs + index * meter.pitch
            y: Theme.space.xxs
            width: meter.pitch - Theme.size.mixerLedGap
            height: Theme.size.mixerLedHeight
            radius: 1
            // dark, an LED keeps a trace of its color; lit, it shines
            color: meter.level > index ? hue : Qt.tint(Theme.hardware.slot, Theme.tint(hue, Theme.wash.hover))
        }
    }
}
