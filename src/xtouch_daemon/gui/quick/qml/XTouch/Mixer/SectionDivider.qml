// The heading of a section of rows (Channels, Playback, Recording, Outputs, Inputs, Sound cards): its name with the
// number of its rows; while it has none, it says so ("Nothing plays"). A click folds the section or shows it again. A
// section of settings, not volumes (`row.apart`: Sound cards), stands apart: more room above it, and a line across the
// list in that room.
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
    implicitHeight: first ? heading.implicitHeight : row.apart ? Theme.size.mixerApartHeight : Theme.size.mixerSectionHeight

    // a section apart: the line across the list, in the middle of the room above the heading
    Rectangle {
        objectName: "rule"
        visible: divider.row.apart && !divider.first
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: -Theme.space.xs
        y: Math.round((divider.height - heading.height - height) / 2)
        height: Theme.size.mixerApartRule
        radius: height / 2
        color: Theme.colors.control_border
    }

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
