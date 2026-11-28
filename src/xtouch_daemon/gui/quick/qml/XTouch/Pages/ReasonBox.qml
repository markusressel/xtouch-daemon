// Why a candidate did not win (`✗ a candidate above it is shown`), in a line under its row. It grows in under the
// row while there is a reason, and shrinks away when there is none; while it shrinks it keeps the old text.
import QtQuick
import XTouch
import XTouch.Controls

Item {
    id: box
    property string reason: ""
    // how much of its color shows (the row is dimmed while it is passed or not reached)
    property real dim: 1
    // the most width it may take: a longer reason is cut with an ellipsis
    property real room: Infinity
    // the last reason there was, for the text that shrinks away
    property string last: ""
    readonly property bool open: reason !== ""

    width: Math.min(label.implicitWidth, room)
    height: open ? label.implicitHeight : 0
    clip: true
    Behavior on height { ResizeAnimation {} }

    onReasonChanged: if (reason !== "") last = reason
    Component.onCompleted: last = reason

    Text {
        id: label
        width: box.width
        elide: Text.ElideRight
        text: "✗ " + (box.open ? box.reason : box.last)
        color: Theme.colors.text_muted
        font.pointSize: Theme.fontSize.body
        opacity: box.open ? box.dim : 0
        Behavior on opacity { ResizeAnimation {} }
    }
}
