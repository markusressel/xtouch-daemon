// How many people, applications or outputs without a channel there are in the what-if: a dot (lit while there is
// any), the name of the pool and a field for the number. `row` is a row of `slots.whatIfGroups` of the kind `count`.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Row {
    id: counter
    required property var row
    required property QtObject slots
    // wide enough for two digits and the buttons of the field
    readonly property real fieldWidth: 96

    spacing: Theme.space.xs
    Dot {
        anchors.verticalCenter: parent.verticalCenter
        size: Theme.dot.medium
        ringWidth: Theme.focusWidth
        on: counter.row.lit
        hue: Theme.colors.tone_good
        offHue: Theme.colors.text_muted
    }
    Text {
        anchors.verticalCenter: parent.verticalCenter
        text: counter.row.name
        color: Theme.colors.text
        font.pointSize: Theme.fontSize.body
    }
    SpinBox {
        objectName: "what_if_count_" + counter.row.name
        from: 0
        to: counter.row.max
        value: counter.row.value
        editable: true
        implicitWidth: counter.fieldWidth
        ToolTip.visible: hovered
        ToolTip.text: counter.row.tip
        onValueModified: counter.slots.whatIfCount(counter.row.name, value)
    }
}
