// A heading of the mixer, over a section of strips or the control surface: its title, the number of its strips in a
// pill (-1: none), a line that says why it is empty (`note`), and a rule to the end of the column.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch

Item {
    id: heading
    property string title: ""
    property int count: -1
    property string note: ""
    property string tip: ""

    implicitHeight: line.implicitHeight

    RowLayout {
        id: line
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        spacing: Theme.space.s

        Label {
            text: heading.title
            font.pointSize: Theme.fontSize.section
            font.weight: Font.DemiBold
            color: Theme.colors.text
            HoverHandler { id: hover }
            ToolTip.visible: hover.hovered && heading.tip !== ""
            ToolTip.text: heading.tip
            ToolTip.delay: Theme.tipDelay
        }
        Rectangle {
            visible: heading.count >= 0
            implicitWidth: Math.max(implicitHeight, number.implicitWidth + 2 * Theme.space.s)
            implicitHeight: number.implicitHeight + Theme.space.xxs * 2
            radius: height / 2
            color: Theme.tint(Theme.colors.text, Theme.layer.press)
            Label {
                id: number
                anchors.centerIn: parent
                text: heading.count
                font.pointSize: Theme.fontSize.caption
                color: Theme.colors.text_muted
            }
        }
        Label {
            objectName: "empty"
            visible: heading.note !== ""
            Layout.leftMargin: Theme.space.xs
            text: heading.note
            color: Theme.colors.text_muted
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space.s
            implicitHeight: 1
            color: Theme.colors.border
        }
    }
}
