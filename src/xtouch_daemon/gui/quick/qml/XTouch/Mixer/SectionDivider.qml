// The heading of a section of strips (Channels, Playback, Recording, Outputs, Inputs): its name with the number of its
// strips and a rule; while it has none, it says so ("Nothing plays").
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch

Item {
    id: divider
    required property string key
    required property var row

    objectName: "section_" + row.section
    implicitHeight: Theme.size.mixerSectionHeight

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.space.xs
        spacing: Theme.space.m

        Label {
            text: divider.row.title.toUpperCase() + "  " + divider.row.count
            font.bold: true
            font.pointSize: Theme.fontSize.caption
            color: Theme.colors.text_muted
            Layout.alignment: Qt.AlignBottom
            HoverHandler { id: hover }
            ToolTip.visible: hover.hovered
            ToolTip.text: divider.row.tip
            ToolTip.delay: Theme.tipDelay
        }
        Label {
            objectName: "empty"
            visible: divider.row.empty !== ""
            text: divider.row.empty
            color: Theme.colors.text_muted
            Layout.alignment: Qt.AlignBottom
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignBottom
            Layout.bottomMargin: Theme.space.xs
            implicitHeight: 1
            color: Theme.colors.border
        }
    }
}
