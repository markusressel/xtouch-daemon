// The heading of a section of the configuration: its title, and its name in brackets as it stands in the file.
// The title is the item `section_title_<name>`.
import QtQuick
import QtQuick.Controls
import XTouch

Row {
    id: heading
    property string title
    property string name

    spacing: Theme.space.m

    Label {
        objectName: "section_title_" + heading.name
        text: heading.title
        font.pointSize: Theme.fontSize.title
        font.bold: true
        color: Theme.colors.text
        anchors.verticalCenter: parent.verticalCenter
    }
    Label {
        text: "[" + heading.name + "]"
        color: Theme.colors.text_muted
        anchors.verticalCenter: parent.verticalCenter
    }
}
