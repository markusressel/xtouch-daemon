// What Simulate can change, in groups that wrap: the mode, the states, the channels, the pools. The groups and the
// controls in them stay while a what-if changes (only their look moves), so a toggle that is clicked keeps its
// focus and the cards below keep their scroll.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Rectangle {
    id: panel
    required property QtObject slots
    // the control of each kind of what-if (`row.kind`)
    readonly property var controlOf: ({
        "mode": "SlotWhatIfMode.qml",
        "toggle": "SlotWhatIfToggle.qml",
        "count": "SlotWhatIfCounter.qml"
    })
    objectName: "what_if_panel"

    implicitHeight: groups.implicitHeight + 2 * Theme.space.s
    implicitWidth: groups.implicitWidth + 2 * Theme.space.m
    radius: Theme.radius.large
    color: Theme.colors.raised
    border.color: Theme.colors.border

    Flow {
        id: groups
        x: Theme.space.m
        y: Theme.space.s
        width: panel.width - 2 * Theme.space.m
        spacing: Theme.space.l

        Repeater {
            model: panel.slots.whatIfGroups
            Column {
                id: group
                required property QtObject modelData
                visible: modelData.shown
                spacing: Theme.space.xs
                Text {
                    text: group.modelData.title.toUpperCase()
                    color: Theme.colors.text_muted
                    font.pointSize: Theme.fontSize.caption
                    font.bold: true
                }
                Flow {
                    // the width of its controls in one row, wrapped at the panel's: a Flow has no implicit width
                    // (0, which a Column would leave out), so it adds up its children itself; `flow` in a Flow is its direction
                    readonly property real natural: {
                        let sum = 0, count = 0
                        for (const child of children)
                            if (child.visible && child.width > 0) { sum += child.width; ++count }
                        return sum + Math.max(0, count - 1) * spacing
                    }
                    width: Math.min(natural, groups.width)
                    spacing: Theme.space.s
                    Repeater {
                        model: group.modelData.items
                        delegate: Loader {
                            id: loader
                            required property var row
                            required property string key
                            // a control of the kind of its row: the file is picked by the kind, and the row follows
                            // the model through a binding (the row changes in place while a what-if changes)
                            Component.onCompleted: setSource(panel.controlOf[row.kind], {
                                row: Qt.binding(() => loader.row),
                                slots: panel.slots
                            })
                        }
                    }
                }
            }
        }
    }
}
