// A row of a `DetailsPopover`: a title with its status and buttons, the explanation, a path, a list and switches. `row`
// is its map from `Details`, `at` its index there; `details` runs its buttons and switches, and a button closes
// `popover` first.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch

Rectangle {
    id: entry
    required property var row
    required property int at
    required property QtObject details
    required property QtObject popover

    // the widest an explanation, a path and an item of a list get: longer lines are hard to read
    readonly property real textWidth: 400
    readonly property real itemWidth: 260
    readonly property real toneBarWidth: 3
    readonly property string bullet: "•"
    readonly property string pathFont: "monospace"
    // the color of the bar and the pill: of the status, or of its kind (`hue`), which is no problem
    readonly property string look: row.hue !== "" ? row.hue : row.tone
    readonly property color hue: Theme.tone(look)
    readonly property bool problem: row.tone === "warn" || row.tone === "bad"

    objectName: "details_row_" + at
    implicitHeight: content.implicitHeight + 2 * Theme.space.s
    radius: Theme.radius.small
    color: problem ? Theme.tint(hue, Theme.wash.rest) : "transparent"
    Rectangle { width: entry.toneBarWidth; height: parent.height; color: entry.hue; radius: 1 }

    ColumnLayout {
        id: content
        anchors { left: parent.left; right: parent.right; top: parent.top
                  leftMargin: Theme.space.m; rightMargin: Theme.space.s; topMargin: Theme.space.s }
        spacing: Theme.space.xs

        RowLayout {
            spacing: Theme.space.s
            visible: entry.row.title !== "" || entry.row.status !== "" || entry.row.actions.length > 0
            Icon { name: entry.row.icon }
            Label {
                visible: entry.row.title !== ""
                text: entry.row.title
                font.bold: true
                color: entry.row.entity !== "" ? Theme.colors[entry.row.entity] : Theme.colors.text
            }
            Pill {
                visible: entry.row.status !== ""
                text: entry.row.status
                tone: entry.look
            }
            Item { Layout.fillWidth: true }
            Repeater {
                model: entry.row.actions
                Button {
                    required property string modelData
                    required property int index
                    objectName: "details_action_" + entry.at + "_" + index
                    text: modelData
                    highlighted: entry.problem && index === 0
                    onClicked: {
                        // the popover closes first, then the button acts
                        const row = entry.at, action = index
                        entry.popover.close()
                        entry.details.run(row, action)
                    }
                }
            }
        }
        HelpText {
            visible: entry.row.text !== ""
            text: entry.row.text
            textFormat: Text.RichText
            Layout.fillWidth: true
            Layout.maximumWidth: entry.textWidth
        }
        Label {
            visible: entry.row.path !== ""
            text: entry.row.path
            elide: Text.ElideMiddle
            font.family: entry.pathFont
            font.pointSize: Theme.fontSize.caption
            Layout.fillWidth: true
            Layout.maximumWidth: entry.textWidth
        }
        Repeater {
            model: entry.row.items
            RowLayout {
                required property var modelData
                spacing: Theme.space.s
                Label { text: entry.bullet; color: modelData.marked ? Theme.colors.accent : Theme.colors.text_muted }
                Label {
                    text: modelData.item
                    color: modelData.marked ? Theme.colors.accent : Theme.colors.text
                    font.weight: modelData.marked ? Font.DemiBold : Font.Normal
                    elide: Text.ElideRight
                    Layout.maximumWidth: entry.itemWidth
                }
                Label {
                    visible: modelData.note !== ""
                    text: modelData.note
                    color: modelData.marked ? Theme.colors.accent : Theme.colors.text_muted
                    font.pointSize: Theme.fontSize.caption
                }
            }
        }
        Row {
            visible: entry.row.toggles.length > 0
            spacing: 0
            Repeater {
                model: entry.row.toggles
                Button {
                    required property var modelData
                    required property int index
                    objectName: "details_toggle_" + entry.at + "_" + index
                    text: modelData.text
                    checked: modelData.on
                    checkable: true
                    focusPolicy: Qt.NoFocus
                    // the popover stays open: `Details` builds the rows again with the new state
                    onClicked: entry.details.toggle(entry.at, index, checked)
                }
            }
        }
    }
}
