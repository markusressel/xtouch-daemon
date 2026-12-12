// The meter of a row: the 8 LEDs of the device stacked from the bottom (`tones`, the colors of the virtual device's
// meter), the red clip LED on top. `level` lights as many from the bottom. An unlit LED keeps a trace of its color;
// the loudest LED stays lit for `Theme.meterHold` after the level falls. The LEDs step; they don't fade.
import QtQuick
import XTouch

Column {
    id: meter
    property int level: 0
    property var tones: []
    // smaller LEDs, for a compact row
    property bool compact: false
    // the loudest level lately
    property int held: 0

    spacing: compact ? Theme.size.mixerLedGapCompact : Theme.size.mixerLedGap
    onLevelChanged: {
        if (level >= held) {
            held = level
            hold.restart()
        }
    }

    Timer {
        id: hold
        interval: Theme.meterHold
        onTriggered: meter.held = meter.level
    }

    Repeater {
        model: meter.tones.length
        Rectangle {
            required property int index
            // the LED from the bottom
            readonly property int number: meter.tones.length - 1 - index
            readonly property color hue: Theme.hardware["meter_" + meter.tones[number]]
            width: Theme.size.mixerLedWidth
            height: meter.compact ? Theme.size.mixerLedCompact : Theme.size.mixerLedHeight
            radius: Theme.radius.small / 2
            color: meter.level > number || meter.held === number + 1 ? hue : Theme.tint(hue, Theme.wash.rest)
        }
    }
}
