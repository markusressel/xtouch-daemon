// The dropdown of a row: where a stream plays to (or an input a recording records), or the choices of a channel.
// `picked(index)` says the entry chosen.
import QtQuick
import QtQuick.Controls

ComboBox {
    id: box
    property var row
    signal picked(int index)

    objectName: "route"
    visible: row.routeControl !== ""
    enabled: row.routeEnabled
    model: row.routeItems
    textRole: "text"
    currentIndex: row.routeIndex
    onActivated: index => box.picked(index)
    ToolTip.visible: hovered && row.routeTip !== ""
    ToolTip.text: row.routeTip
}
