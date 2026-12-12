// The heading of a section of rows (Channels, Playback, Recording, Outputs, Inputs): its name with the number of its
// rows; while it has none, it says so ("Nothing plays").
import QtQuick
import XTouch

Item {
    id: divider
    required property string key
    required property var row

    objectName: "section_" + row.section
    implicitHeight: Theme.size.mixerSectionHeight

    SectionHeading {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Theme.space.xs
        title: divider.row.title
        count: divider.row.count
        note: divider.row.empty
        tip: divider.row.tip
    }
}
