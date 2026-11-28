// What a state in the bar says: its value and why, its override (real, with ways to change it) and what Simulate
// does with it. An action closes the popover. `toggleAt` opens it for a state at its button. What it says is live: it is
// read again whenever the states of the bar change, so an override picked from the daemon shows at once.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Popover {
    id: popover
    required property QtObject slots
    // the name of the state it is about
    property string stateKey: ""
    // what the backend tells of that state (`stateInfo`): the name, whether the daemon tells it, the entries
    property var info: ({ name: "", unknown: true, entries: [] })

    title: info.name
    preferredWidth: 380

    // opens it for the state `key` at `button`, or closes it when it is open there already
    function toggleAt(button, key) {
        if (visible && anchor === button) {
            close()
            return
        }
        stateKey = key
        anchor = button
        refresh()
        open()
    }
    function refresh() {
        info = slots.stateInfo(stateKey)
    }

    // the states of the bar changed
    Connections {
        target: popover.slots.stateButtons
        function onDataChanged() { if (popover.visible) popover.refresh() }
    }

    Label {
        visible: popover.info.unknown
        Layout.fillWidth: true
        text: "The daemon doesn't tell this state yet."
        color: Theme.colors.text_muted
        wrapMode: Text.Wrap
    }
    Repeater {
        model: popover.info.entries
        ColumnLayout {
            id: entry
            required property var modelData
            Layout.fillWidth: true
            spacing: Theme.space.xs
            RowLayout {
                spacing: Theme.space.s
                Label {
                    visible: entry.modelData.title !== ""
                    text: entry.modelData.title
                    font.bold: true
                }
                Pill {
                    visible: entry.modelData.status !== ""
                    text: entry.modelData.status
                    tone: entry.modelData.tone
                }
            }
            RichFadeText {
                Layout.fillWidth: true
                markup: entry.modelData.markup
            }
            Flow {
                Layout.fillWidth: true
                spacing: Theme.space.xs
                Repeater {
                    model: entry.modelData.actions
                    Button {
                        required property var modelData
                        objectName: "state_action_" + modelData.id
                        text: modelData.text
                        onClicked: {
                            popover.slots.stateAction(modelData.id)
                            popover.close()
                        }
                    }
                }
            }
        }
    }
}
