// The right of a page with a list of entries (Channels, States): what the entry picked is, in a column that scrolls.
// What it contains goes into the column. When `dipKey` changes (another entry) the column dips and comes back; with
// `glide` its height follows what comes and goes in it.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

SmoothScroll {
    id: pane
    // changes with the entry shown
    property var dipKey: ""
    property bool glide: false
    // the room to the right of the column: the scroll bar
    readonly property real inset: Theme.space.l
    default property alias body: column.data
    // the entry shows the slot `slot`
    signal slotPicked(int slot)

    contentHeight: Math.max(height, content.y + content.height + endRoom)

    Dip { item: column; key: pane.dipKey }

    Item {
        id: content
        x: Theme.space.s
        y: Theme.space.s
        width: pane.width - Theme.space.s - pane.inset
        height: column.height
        Behavior on height { enabled: pane.glide; ResizeAnimation {} }

        Column {
            id: column
            width: parent.width
            spacing: Theme.space.m
        }
    }
}
