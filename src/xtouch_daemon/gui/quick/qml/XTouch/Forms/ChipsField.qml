// A list of names as chips that wrap like text, and a field to add one: Enter (or a pick from the suggestions) adds
// it, the cross on a chip removes it. A preset (`@browsers`) is a chip with an outline only and tells what it stands for.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: field
    focusTarget: edit
    readonly property var values: shown ?? []
    // the chips and the text field to add one wrap together; the field is this wide at least and at most
    readonly property real addMinWidth: 140
    readonly property real addMaxWidth: 220
    readonly property real chipHeight: Theme.controlHeight - 6
    // the cross of a chip sits inside its pill, this far from its edge
    readonly property real removeInset: 2
    readonly property real removeSize: chipHeight - 2 * removeInset
    readonly property bool suggests: row.suggestKey !== ""
    readonly property string preset: row.spec.presets

    implicitHeight: flow.implicitHeight

    function add(text) {
        const value = text.trim()
        if (value === "" || values.indexOf(value) >= 0) return
        commit([...values, value])
    }

    function remove(index) {
        commit(values.filter((_, at) => at !== index))
    }

    Flow {
        id: flow
        width: parent.width
        spacing: Theme.space.xs

        add: GrowTransition { fromScale: 0.8 }
        move: SlideTransition { axes: "x,y" }

        Repeater {
            model: field.values
            // as high as the field to add one, so the pill sits in the middle of its line
            Item {
                id: chip
                required property string modelData
                required property int index
                objectName: "chip_" + modelData
                readonly property string tip: field.preset !== "" ? field.form.presetTip(field.row.spec.name, modelData) : ""
                readonly property bool isPreset: tip !== ""
                height: edit.height
                width: pill.width
                HoverHandler { id: hover }
                ToolTip.visible: hover.hovered && chip.tip !== ""
                ToolTip.text: chip.tip

                Rectangle {
                    id: pill
                    anchors.verticalCenter: parent.verticalCenter
                    height: field.chipHeight
                    width: label.implicitWidth + Theme.space.s + Theme.space.xs + remove.width + field.removeInset
                    radius: Theme.radius.pill
                    color: chip.isPreset ? "transparent" : Theme.tint(Theme.colors.accent, Theme.wash.hover)
                    border.width: 1
                    border.color: chip.isPreset ? Theme.colors.accent : Theme.colors.control_border
                    Behavior on color { ColorFade {} }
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
                        round: true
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
        }

        SuggestingTextField {
            id: edit
            objectName: "add_" + field.spec.name
            width: Math.max(field.addMinWidth, Math.min(field.width, field.addMaxWidth))
            placeholderText: field.values.length === 0 ? "Add… (" + field.placeholder + ")" : "Add…"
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
        }
    }
}
