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
    readonly property real pitch: (width + Theme.size.mixerLedGap) / Math.max(1, tones.length)

    implicitHeight: Theme.size.mixerLedHeight

    Repeater {
        model: meter.tones
        Rectangle {
            required property int index
            required property string modelData
            readonly property color hue: Theme.hardware["meter_" + modelData]
            x: index * meter.pitch
            width: meter.pitch - Theme.size.mixerLedGap
            height: meter.height
            radius: 1
            color: meter.level > index ? hue : Qt.tint(Theme.hardware.led_off, Theme.tint(hue, Theme.wash.rest))
        }
    }
}
