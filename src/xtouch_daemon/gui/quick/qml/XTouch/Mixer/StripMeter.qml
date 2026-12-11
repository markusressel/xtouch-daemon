// The meter beside a fader, as the LEDs of the device: `level` lights as many from the bottom, in the colors of `tones`
// (one per LED: `low`, `mid`, `high`), and the clip LED on top lights above them all. The LEDs step; they don't fade.
import QtQuick
import XTouch
import XTouch.Controls

Item {
    id: meter
    property int level: 0
    property var tones: []
    readonly property int count: tones.length + 1
    readonly property real pitch: (height + Theme.size.mixerLedGap) / count

    implicitWidth: Theme.size.mixerLedWidth

    Repeater {
        model: meter.count
        Rectangle {
            required property int index
            // the clip LED is the last, at the top
            readonly property bool clip: index === meter.tones.length
            readonly property color hue: clip ? Theme.hardware.meter_high : Theme.hardware["meter_" + meter.tones[index]]
            readonly property bool lit: clip ? meter.level > meter.tones.length : meter.level > index
            width: meter.width
            height: meter.pitch - Theme.size.mixerLedGap
            y: meter.height - (index + 1) * meter.pitch + Theme.size.mixerLedGap
            radius: 1
            color: lit ? hue : Qt.tint(Theme.hardware.led_off, Theme.tint(hue, Theme.wash.rest))
        }
    }
}
