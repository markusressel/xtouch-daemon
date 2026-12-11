// The start of a section of strips (Channels, Playback, Recording, Outputs, Inputs): its name upright, with the number
// of its strips; while it has none, a card beside it says so ("Nothing plays").
import QtQuick
import QtQuick.Controls
import XTouch

Item {
    id: divider
    required property string key
    required property var row
    property bool compact: false

    objectName: "section_" + row.section
    implicitWidth: Theme.size.mixerSectionWidth + (row.empty !== "" ? emptyCard.width + Theme.space.s : 0)

    Rectangle {
        id: rule
        x: Theme.size.mixerSectionWidth / 2
        width: 1
        height: parent.height
        color: Theme.colors.border
    }
    Label {
        // upright, read from the bottom
        anchors.centerIn: rule
        rotation: -90
        text: divider.row.title.toUpperCase() + "  " + divider.row.count
        font.bold: true
        font.pointSize: Theme.fontSize.caption
        color: Theme.colors.text_muted
        // the rule shows through around the words
        background: Rectangle { color: Theme.colors.surface; anchors.margins: -Theme.space.xs; anchors.fill: parent }
        HoverHandler { id: hover }
        ToolTip.visible: hover.hovered
        ToolTip.text: divider.row.tip
        ToolTip.delay: Theme.tipDelay
    }

    Rectangle {
        id: emptyCard
        objectName: "empty"
        visible: divider.row.empty !== ""
        x: Theme.size.mixerSectionWidth + Theme.space.s
        width: divider.compact ? Theme.size.mixerStripCompact : Theme.size.mixerStripWidth
        height: parent.height
        radius: Theme.radius.large
        color: "transparent"
        border.width: 1
        border.color: Theme.colors.border
        Label {
            anchors.centerIn: parent
            width: parent.width - 2 * Theme.space.s
            text: divider.row.empty
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            color: Theme.colors.text_muted
        }
    }
}
