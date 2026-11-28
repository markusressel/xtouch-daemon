// An entry of the controls of a slot (`[controls].<n>`) in a box: its title with the buttons to move and remove it, its
// When, the parts it sets (`SlotControlParts`) and a way to add another part. It is red-framed while it has a problem.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls
import XTouch.Forms

Rectangle {
    id: box
    // a row of `controls.entries`
    required property var row
    // the controls of the slot (`SlotControls`): what the buttons and fields change
    required property QtObject controls

    objectName: "entry_" + row.index
    implicitHeight: inner.implicitHeight + 2 * Theme.space.s
    height: implicitHeight
    Behavior on height { ResizeAnimation {} }
    radius: Theme.radius.large
    color: Theme.colors.sunken
    border.width: row.error !== "" ? Theme.focusWidth : 1
    border.color: row.error !== "" ? Theme.colors.error : Theme.colors.border
    Behavior on border.color { ColorFade {} }

    ColumnLayout {
        id: inner
        x: Theme.space.m
        y: Theme.space.s
        width: box.width - Theme.space.m - Theme.space.s
        spacing: Theme.space.xs

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space.xs
            RichFadeText {
                Layout.fillWidth: true
                text: box.row.title
                color: Theme.colors.text_muted
                bold: true
                wrapMode: Text.NoWrap
                pointSize: Theme.fontSize.caption
            }
            IconButton {
                visible: box.row.many
                iconName: "arrow-up"
                tip: "Move the entry up: it acts before the ones below"
                enabled: box.row.canUp
                onClicked: box.controls.moveEntry(box.row.index, -1)
            }
            IconButton {
                visible: box.row.many
                iconName: "arrow-down"
                tip: "Move the entry down"
                enabled: box.row.canDown
                onClicked: box.controls.moveEntry(box.row.index, 1)
            }
            IconButton {
                iconName: "delete-outline"
                tip: "Remove the entry"
                onClicked: box.controls.removeEntry(box.row.index)
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space.s
            Label { text: "When" }
            ConditionField {
                objectName: "entry_when_" + box.row.index
                Layout.fillWidth: true
                text: box.row.when
                present: false
                stateNames: box.controls.whenStates
                targets: box.controls.whenTargets
                onCommitted: text => box.controls.setWhen(box.row.index, text)
            }
        }
        RichFadeText {
            Layout.fillWidth: true
            markup: box.row.whenHelp
        }
        ProblemText {
            Layout.fillWidth: true
            text: box.row.whenError
        }
        // the parts the entry sets: the option rows of the forms
        SlotControlParts {
            Layout.fillWidth: true
            controls: box.controls
            entryIndex: box.row.index
        }
        ActionChoice {
            objectName: "add_part_" + box.row.index
            visible: box.row.missing.length > 0
            placeholder: "Add a part"
            tip: "Claims another part of the slot in this entry"
            items: box.row.missing
            onPicked: name => box.controls.addPart(box.row.index, name)
        }
        ProblemText {
            Layout.fillWidth: true
            text: box.row.error
        }
    }
}
