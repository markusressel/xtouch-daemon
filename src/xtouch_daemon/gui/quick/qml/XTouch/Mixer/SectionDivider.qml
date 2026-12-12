// The heading of a section of rows (Channels, Playback, Recording, Outputs, Inputs): its name with the number of its
// rows; while it has none, it says so ("Nothing plays"). A click folds the section or shows it again.
import QtQuick
import XTouch

Item {
    id: divider
    required property string key
    required property var row
    required property QtObject mixer
    // the first section starts at the top of the window: no room above it for a section before
    property bool first: false

    objectName: "section_" + row.section
    implicitHeight: first ? heading.implicitHeight : Theme.size.mixerSectionHeight

    SectionHeading {
        id: heading
        objectName: "heading_" + divider.row.section
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: -Theme.space.xs
        title: divider.row.title
        count: divider.row.count
        note: divider.row.empty
        tip: divider.row.tip
        collapsed: divider.row.collapsed
        summary: divider.row.summary
        onClicked: divider.mixer.toggleSection(divider.row.section)
    }
}
