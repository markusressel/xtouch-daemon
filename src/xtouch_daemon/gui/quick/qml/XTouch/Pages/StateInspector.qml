// The right of the page States: the state or mode picked (its id, where it is used, what the daemon says about it, its
// override and its last day), and the form in the order of the questions (see `StateForm`). What comes and goes grows
// in and out.
import QtQuick
import XTouch
import XTouch.Controls

InspectorPane {
    id: pane
    required property QtObject backend
    readonly property var info: backend.inspector

    objectName: "state_inspector"
    dipKey: backend.current
    glide: true

    Connections {
        target: pane.backend
        function onRenameRequested() { header.focusId() }
    }

    Reveal {
        width: parent.width
        shown: pane.info.empty
        RichFadeText {
            objectName: "states_empty"
            width: parent.width
            markup: pane.backend.tools.help(pane.info.emptyText, Theme.mode, "", "")
        }
    }

    Reveal {
        width: parent.width
        shown: !pane.info.empty
        Column {
            width: parent.width
            spacing: Theme.space.m

            StateHeader {
                id: header
                width: parent.width
                backend: pane.backend
                onSlotPicked: slot => pane.slotPicked(slot)
            }
            StateForm {
                width: parent.width
                backend: pane.backend
            }
        }
    }
}
