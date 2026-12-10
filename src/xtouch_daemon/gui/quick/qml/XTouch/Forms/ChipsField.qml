// A list of names as chips inside one box that is drawn like a text field: the chips wrap like text, and the place to
// type one more fills the rest of the last line (a line of its own when the rest is too short). Enter (or a pick from
// the suggestions) adds a name, the cross on a chip removes it, and so does Backspace in the empty field for the last
// one. The box keeps its place and width; only its height grows with the lines. A preset (`@browsers`) is a chip with
// an outline only and tells what it stands for.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: field
    focusTarget: edit
    // a cell of a table or a binding gives its value as written: a list may be one string
    readonly property var values: form.tools.chips(shown ?? null)
    // the place to type is this wide at least: with less room left on the line it starts a line of its own
    readonly property real addMinWidth: 140
    // the room between the frame of the box and a chip
    readonly property real inset: 3
    readonly property real chipHeight: Theme.controlHeight - 2 * inset
    // concentric with the frame of the box: its radius less the room between them
    readonly property real chipRadius: Math.max(0, Theme.radius.medium - inset)
    // the cross of a chip sits inside it, this far from its edge
    readonly property real removeInset: 2
    readonly property real removeSize: chipHeight - 2 * removeInset
    readonly property bool suggests: row.suggestKey !== ""
    readonly property string preset: row.spec.presets
    // the room left on the last line of chips, worked out from their widths as the Flow lays them out (not from
    // where they are: a chip that slides there is somewhere else meanwhile)
    readonly property real rest: {
        let x = 0
        for (let at = 0; at < chips.count; at++) {
            const chip = chips.itemAt(at)
            if (!chip) continue
            if (x > 0 && x + chip.width > flow.width) x = 0
            x += chip.width + flow.spacing
        }
        return flow.width - x
    }

    implicitHeight: box.height

    function add(text) {
        const value = text.trim()
        if (value === "" || values.indexOf(value) >= 0) return
        commit([...values, value])
    }

    function remove(index) {
        commit(values.filter((_, at) => at !== index))
    }

    Item {
        id: box
        objectName: "chips_" + field.spec.name
        width: parent.width
        height: flow.implicitHeight + 2 * field.inset

        FieldFrame {
            anchors.fill: parent
            problem: field.problem
            focused: edit.activeFocus
            hovered: hover.hovered
        }
        HoverHandler { id: hover; cursorShape: Qt.IBeamCursor }
        // a press on the box beside the chips goes to the place to type
        MouseArea {
            anchors.fill: parent
            onPressed: edit.forceActiveFocus()
        }

        Flow {
            id: flow
            x: field.inset
            y: field.inset
            width: parent.width - 2 * field.inset
            spacing: Theme.space.xs

            add: GrowTransition { fromScale: 0.8 }
            move: SlideTransition { axes: "x,y" }

            Repeater {
                id: chips
                model: field.values
                Rectangle {
                    id: chip
                    required property string modelData
                    required property int index
                    objectName: "chip_" + modelData
                    readonly property string tip: field.preset !== "" ? field.form.presetTip(field.row.spec.name, modelData) : ""
                    readonly property bool isPreset: tip !== ""
                    height: field.chipHeight
                    width: label.implicitWidth + Theme.space.s + Theme.space.xs + remove.width + field.removeInset
                    radius: field.chipRadius
                    color: chip.isPreset ? "transparent" : Theme.tint(Theme.colors.accent, Theme.wash.hover)
                    border.width: 1
                    border.color: chip.isPreset ? Theme.colors.accent : Theme.colors.control_border
                    Behavior on color { ColorFade {} }
                    HoverHandler { id: chipHover; cursorShape: Qt.ArrowCursor }
                    ToolTip.visible: chipHover.hovered && chip.tip !== ""
                    ToolTip.text: chip.tip

                    Label {
                        id: label
                        x: Theme.space.s
                        anchors.verticalCenter: parent.verticalCenter
                        text: chip.modelData
                        color: Theme.colors.text
                    }
                    IconButton {
                        id: remove
                        objectName: "chip_remove_" + chip.modelData
                        anchors { right: parent.right; rightMargin: field.removeInset; verticalCenter: parent.verticalCenter }
                        corner: Math.max(0, field.chipRadius - field.removeInset)
                        width: field.removeSize
                        height: field.removeSize
                        iconName: "close"
                        tip: "Remove '" + chip.modelData + "'"
                        icon.width: Theme.iconSize.small
                        icon.height: Theme.iconSize.small
                        onClicked: field.remove(chip.index)
                    }
                }
            }

            SuggestingTextField {
                id: edit
                objectName: "add_" + field.spec.name
                width: field.rest >= field.addMinWidth ? field.rest : flow.width
                height: field.chipHeight
                // the box draws the frame; the text starts where the text of the other fields does
                background: null
                topPadding: 0
                bottomPadding: 0
                leftPadding: Theme.space.s - field.inset
                rightPadding: Theme.space.s - field.inset
                listGap: field.inset + 2
                // what it is for, and what an empty list means where that is said (`default: …`)
                placeholderText: "Type to add…"
                    + (field.values.length === 0 && field.placeholder !== "" ? " (" + field.placeholder + ")" : "")
                suggesting: field.suggests
                changes: field.form.tools
                provider: text => field.form.suggestions(field.row.suggestKey, field.row.suggestLine, text, Theme.mode)
                onAccepted: {
                    field.add(text)
                    text = ""
                }
                onPicked: value => {
                    field.add(value)
                    text = ""
                }
                onBackedOut: if (field.values.length > 0) field.remove(field.values.length - 1)
            }
        }
    }
}
