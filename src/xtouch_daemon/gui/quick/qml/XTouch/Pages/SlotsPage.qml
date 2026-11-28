// The page Slots: the state bar with Simulate on top, the cards of the 8 slots on the left and the inspector (or the
// overview) on the right, with a handle between them that keeps its place. Esc ends Simulate.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Item {
    id: page
    required property QtObject app
    readonly property QtObject slots: app.slots
    // the least width of the cards and of the inspector
    readonly property real paneMinimum: 320
    objectName: "slots_page"

    Shortcut {
        sequence: "Escape"
        enabled: page.slots.simulating && page.visible
        onActivated: page.slots.toggleSimulate(false)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: Theme.space.s
        spacing: Theme.space.s

        SlotBar {
            slots: page.slots
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space.s
            Layout.rightMargin: Theme.space.m
        }

        Reveal {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space.s
            Layout.rightMargin: Theme.space.l
            shown: page.slots.simulating
            SlotWhatIf {
                width: parent.width
                slots: page.slots
            }
        }

        PaneSplit {
            objectName: "slot_panes"
            Layout.fillWidth: true
            Layout.fillHeight: true
            share: page.slots.pane.share
            minimumFirst: page.paneMinimum
            minimumSecond: page.paneMinimum
            onMoved: share => page.slots.pane.share = share
            onReleased: page.slots.pane.keep()

            SlotCards {
                slots: page.slots
            }
            SlotInspector {
                slots: page.slots
            }
        }
    }
}
