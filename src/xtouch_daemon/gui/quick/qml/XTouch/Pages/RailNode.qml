// The rail of a card at the left of a row: a line through the row, and its node on it, filled in green while the slot
// shows this row, with a frame in grey where it was passed. The line starts at the node in the first row and ends
// at it in the last. Fills the row; `nodeY` is where the node sits.
import QtQuick
import XTouch
import XTouch.Controls

Item {
    id: rail
    // a row of a card (`slots_data.candidate_data`): `first`, `last` and `state`
    required property var row
    // the width of the rail: the line and the node are in the middle of it
    required property real railWidth
    required property real nodeY
    readonly property alias node: node

    // the line
    Rectangle {
        x: rail.railWidth / 2 - width / 2
        width: 2
        y: rail.row.first ? rail.nodeY : 0
        height: (rail.row.last ? rail.nodeY : rail.height) - y
        color: Theme.colors.control_border
    }
    Rectangle {
        id: node
        objectName: "node"
        readonly property bool on: rail.row.state === "shown"
        readonly property int radiusOf: Theme.dot.medium / 2
        x: rail.railWidth / 2 - radiusOf
        y: rail.nodeY - radiusOf
        width: 2 * radiusOf
        height: width
        radius: radiusOf
        color: on ? Theme.colors.tone_good : Theme.colors.raised
        border.width: Theme.focusWidth
        border.color: on ? Theme.colors.tone_good
            : rail.row.state === "passed" ? Theme.colors.text_muted : Theme.colors.control_border
        scale: on ? 1.2 : 1.0
        Behavior on color { ColorFade {} }
        Behavior on border.color { ColorFade {} }
        Behavior on scale { NumberAnimation { duration: Theme.resize; easing.type: Easing.OutBack } }
    }
}
