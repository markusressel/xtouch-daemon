// The top of the page: the button Simulate (it stays put), the states with their dots (click for their override, or
// to simulate them the other way) and, while Simulate runs, where it shows. What-ifs take the place of nothing: they
// open as a panel below (see `SlotWhatIf.qml`).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Item {
    id: bar
    required property QtObject slots
    objectName: "slot_bar"
    implicitHeight: Theme.controlHeight

    Button {
        id: simulate
        objectName: "simulate"
        text: "Simulate"
        icon.source: "image://icon/flask-outline"
        // not checkable, so a click never toggles it: it shows what is (`simulating`) and a click asks the backend
        checked: bar.slots.simulating
        enabled: bar.slots.simulateEnabled
        onClicked: bar.slots.toggleSimulate(!bar.slots.simulating)
        ToolTip.visible: hovered
        ToolTip.text: bar.slots.simulateTip
    }

    // the states: gone while what-ifs show
    Item {
        id: states
        objectName: "state_buttons"
        x: simulate.width + Theme.space.s
        height: parent.height
        width: bar.slots.simulating ? 0 : buttons.implicitWidth
        opacity: bar.slots.simulating ? 0 : 1
        clip: true
        visible: opacity > 0
        Behavior on width { ResizeAnimation {} }
        Behavior on opacity { ResizeAnimation {} }

        Row {
            id: buttons
            spacing: Theme.space.s
            Repeater {
                model: bar.slots.stateButtons
                SlotStateButton {
                    id: stateButton
                    required property var row
                    required property string key
                    objectName: "state_" + key
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.text
                    known: row.known
                    lit: row.on
                    tip: row.tip
                    onClicked: popover.toggleAt(stateButton, key)
                }
            }
        }
    }

    // where Simulate shows
    Item {
        x: simulate.width + Theme.space.s
        height: parent.height
        width: note.implicitWidth
        opacity: bar.slots.simulating ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { ResizeAnimation {} }
        FadeText {
            id: note
            objectName: "device_note"
            anchors.verticalCenter: parent.verticalCenter
            text: bar.slots.deviceNote
            color: Theme.colors.text_muted
        }
    }

    SlotStatePopover {
        id: popover
        objectName: "state_popover"
        slots: bar.slots
    }
}
