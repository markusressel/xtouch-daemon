// The dropdown of a row: where a stream plays to (or an input a recording records), or the choices of a channel.
// While the stream is pinned to the output it shows (it doesn't follow the default), a pin stands before its name.
// `picked(index)` says the entry chosen.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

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
    leftPadding: row.routePinned ? pin.x + pin.width + Theme.space.xs : Theme.space.s
    onActivated: index => box.picked(index)
    ToolTip.visible: hovered && row.routeTip !== ""
    ToolTip.text: row.routeTip

    Icon {
        id: pin
        objectName: "pinned"
        visible: box.row.routePinned
        name: "pin-outline"
        x: Theme.space.s
        anchors.verticalCenter: parent.verticalCenter
        color: Theme.colors.text_muted
    }
}
