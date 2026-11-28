// A placeholder in the shape of what is coming: a title and rows of a name and a field, as quiet bars. It shows while a
// page or a form is built (`KeptLoader.placeholder`), so the layout does not jump when the content arrives. It takes the
// width of its parent; `rows` says how many rows of options it makes room for.
import QtQuick
import XTouch

Column {
    id: skeleton
    objectName: "skeleton"
    property int rows: 6
    // whether the title bar comes first
    property bool titled: true
    // the width of the column of names
    property real nameWidth: 5 * Theme.controlHeight
    readonly property color bar: Theme.tint(Theme.colors.text, Theme.layer.hover)

    width: parent ? parent.width : 0
    spacing: Theme.space.m

    component Bar: Rectangle {
        color: skeleton.bar
        radius: Theme.radius.medium
    }

    Bar {
        visible: skeleton.titled
        width: Math.max(0, skeleton.width - 2 * skeleton.padding) * 0.3
        height: Theme.controlHeight * 0.6
    }
    Repeater {
        model: skeleton.rows
        Row {
            id: row
            required property int index
            spacing: Theme.space.l
            // the widths vary a little from row to row, as real fields do
            readonly property real share: 0.4 + 0.1 * ((index * 7) % 4)
            Bar {
                width: skeleton.nameWidth * (0.6 + 0.1 * ((row.index * 3) % 4))
                height: Theme.controlHeight * 0.5
                anchors.verticalCenter: parent.verticalCenter
            }
            Bar {
                width: Math.max(0, skeleton.width - 2 * skeleton.padding - skeleton.nameWidth - row.spacing) * row.share
                height: Theme.controlHeight
            }
        }
    }
}
