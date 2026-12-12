// The lines of the tree of a row (`tree`: `parent`, `child`, `last`, or none): a line from the bar of a channel
// (`stem`, its x) down along the rows under it, from below its bar (`from`) on the channel's row, and an elbow at
// `middle` to each row under it, as long as its `indent`. It fills the row.
import QtQuick
import XTouch

Item {
    id: lines
    property string tree: ""
    property real stem: 0
    property real indent: 0
    property real from: 0
    property real middle: height / 2
    readonly property color color: Theme.tint(Theme.colors.text_muted, Theme.wash.outline)

    Rectangle {
        objectName: "tree"
        visible: lines.tree !== ""
        x: lines.stem - width / 2
        y: lines.tree === "parent" ? lines.from : 0
        width: Theme.size.mixerTreeLine
        height: lines.tree === "last" ? lines.middle - y : lines.height - y
        color: lines.color
    }
    Rectangle {
        visible: lines.tree === "child" || lines.tree === "last"
        x: lines.stem
        y: lines.middle - height / 2
        width: lines.indent - Theme.space.xs
        height: Theme.size.mixerTreeLine
        color: lines.color
    }
}
