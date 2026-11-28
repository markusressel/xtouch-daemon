// The mode in the what-ifs: a list of the modes, the one the what-if has picked. A pick asks the backend for it; the list
// follows `row.current`. `row` is a row of `slots.whatIfGroups` of the kind `mode`.
import QtQuick
import QtQuick.Controls
import XTouch

ComboBox {
    id: mode
    required property var row
    required property QtObject slots
    // wide enough for the usual names of modes
    readonly property real preferredWidth: 160

    objectName: "what_if_mode"
    model: row.modes
    currentIndex: Math.max(0, find(row.current))
    implicitWidth: preferredWidth
    ToolTip.visible: hovered
    ToolTip.text: row.tip
    onActivated: index => mode.slots.whatIfMode(model[index])
}
