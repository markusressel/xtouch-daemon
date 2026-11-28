// What a pill means in full, a click away: a heading, an intro, and a row per thing with its status, its explanation and
// its buttons (the QML side of `Details` of details.py). The rows are made when it opens; a button closes it first,
// the buttons next to the heading and the switches of a row leave it open.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import XTouch

Popover {
    id: root
    required property QtObject details
    objectName: "details"
    title: details.heading
    preferredWidth: 440

    onAboutToShow: { details.refresh(); details.isOpen = true }
    onClosed: details.isOpen = false

    Row {
        visible: root.details.headerActions.length > 0
        spacing: Theme.space.xs
        Repeater {
            model: root.details.headerActions
            Button {
                required property string modelData
                required property int index
                objectName: "details_header_" + index
                text: modelData
                focusPolicy: Qt.TabFocus
                onClicked: root.details.header(index)
            }
        }
    }

    HelpText {
        visible: text !== ""
        text: root.details.intro
        Layout.fillWidth: true
        textFormat: Text.RichText
    }

    Repeater {
        model: root.details.entries
        delegate: Item {
            id: holder
            required property var modelData
            required property int index
            Layout.fillWidth: true
            implicitHeight: loader.implicitHeight

            // a Loader per row: a group and an entry have different parts, and only one of them is made
            Loader {
                id: loader
                width: parent.width
                sourceComponent: holder.modelData.group ? groupRow : entryRow
            }
            Component {
                id: groupRow
                DetailsGroup { row: holder.modelData }
            }
            Component {
                id: entryRow
                DetailsEntry {
                    row: holder.modelData
                    at: holder.index
                    details: root.details
                    popover: root
                }
            }
        }
    }
}
