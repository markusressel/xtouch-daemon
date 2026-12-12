// A heading of the mixer, over a section of rows: its title, the number of its rows in a pill, and a line that says
// why it is empty (`note`). A section with rows folds by a click on its heading (or Space or Enter while it has the
// focus): the chevron turns, and the folded heading says in one line what it holds (`summary`).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

AbstractButton {
    id: heading
    property string title: ""
    property int count: -1
    property string note: ""
    property string tip: ""
    property bool collapsed: false
    property string summary: ""
    readonly property bool foldable: count > 0

    enabled: foldable
    focusPolicy: foldable ? Qt.StrongFocus : Qt.NoFocus
    hoverEnabled: true
    padding: Theme.space.xxs
    leftPadding: Theme.space.xs
    rightPadding: Theme.space.xs
    implicitHeight: line.implicitHeight + topPadding + bottomPadding
    Accessible.name: title
    Accessible.description: tip
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()

    ToolTip.visible: hovered && tip !== ""
    ToolTip.text: tip
    ToolTip.delay: Theme.tipDelay

    background: Rectangle {
        radius: Theme.radius.small
        color: heading.down ? Theme.tint(Theme.colors.text, Theme.layer.press)
             : heading.hovered && heading.foldable ? Theme.tint(Theme.colors.text, Theme.layer.hover)
             : "transparent"
        border.width: heading.visualFocus ? Theme.focusWidth : 0
        border.color: Theme.colors.focus
        Behavior on color { ColorFade {} }
    }

    contentItem: RowLayout {
        id: line
        spacing: Theme.space.s

        Icon {
            objectName: "chevron"
            // its room stays in an empty section: the titles line up
            opacity: heading.foldable ? 1 : 0
            name: "chevron-down"
            color: Theme.colors.text_muted
            rotation: heading.collapsed ? -90 : 0
            Behavior on rotation { ResizeAnimation {} }
        }
        Label {
            text: heading.title
            font.weight: Font.DemiBold
            color: Theme.colors.text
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
        FadeText {
            objectName: "summary"
            visible: heading.collapsed && heading.summary !== ""
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space.xs
            text: heading.summary
            color: Theme.colors.text_muted
            elide: Text.ElideRight
        }
        Item { Layout.fillWidth: true; visible: !heading.collapsed || heading.summary === "" }
    }
}
