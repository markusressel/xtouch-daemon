// A row of a form that is no option: a label in a column of `labelWidth` (the one the options of the form use too), and
// what it is about next to it, which gets the rest of the width. Without a `label` it is the indented line under a row
// (a help text, a problem).
import QtQuick
import QtQuick.Controls
import XTouch

Row {
    id: row
    property string label
    required property real labelWidth
    default property alias content: holder.data

    spacing: Theme.space.s

    Label {
        width: row.labelWidth
        // an empty label takes no height: the row is as high as what it holds
        height: text === "" ? 0 : implicitHeight
        text: row.label
        anchors.verticalCenter: parent.verticalCenter
    }
    Item {
        id: holder
        width: row.width - row.labelWidth - row.spacing
        height: childrenRect.height
    }
}
