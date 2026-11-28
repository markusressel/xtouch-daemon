// The controls of the slot picked (`[controls].<n>`): a box per entry with its When, the parts it sets and a way to
// add one, and a way to add an entry. The fields of the parts are the option rows of the forms (`SlotControlParts`).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls
import XTouch.Forms

Column {
    id: view
    required property QtObject controls
    objectName: "slot_controls"
    spacing: Theme.space.xs

    SectionHeader {
        text: view.controls.title
        topPadding: Theme.space.m
    }
    RichFadeText {
        width: parent.width
        markup: view.controls.help
    }

    AnimatedList {
        id: entries
        width: parent.width
        spacing: Theme.space.s
        model: view.controls.entries
        delegate: ControlsEntryBox {
            required property string key
            width: ListView.view.width
            controls: view.controls
        }
    }

    ActionChoice {
        objectName: "add_controls"
        placeholder: view.controls.addPlaceholder
        tip: view.controls.addTip
        items: view.controls.addChoices
        onPicked: name => view.controls.addEntry(name)
    }
    ProblemText {
        width: parent.width
        text: view.controls.error
    }
}
