// The page States: the modes and states in a list on the left (a dot for what the daemon says now; Add, Duplicate and
// Remove under it), and on the right what the one picked is, with its sources or its condition, its delays and what the
// daemon says about it. The page is an `EntryPage`.
import QtQuick
import XTouch
import XTouch.Controls

EntryPage {
    id: page
    entries: app.states
    entity: "state"
    heading: "States"
    removeTip: "Remove the state or mode (Del)"
    objectName: "states_page"

    // the dot after the name: filled while on, a ring while off, none without a daemon
    trailing: Component {
        Dot {
            property var row: ({})
            objectName: "dot"
            visible: row.dot !== null && row.dot !== undefined
            on: row.dot === true
            hue: Theme.colors.state
        }
    }

    StateInspector {
        backend: page.entries
        onSlotPicked: slot => page.showSlot(slot)
    }
}
