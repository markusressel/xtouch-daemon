// The options of an open card of a list of tables (see `TableEntry`): a row per column. A column the form folds (the
// sound card of a device, see `forms/tables.py`) stays behind a button until it is set or the button is clicked.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Column {
    id: body
    required property var field
    required property int position
    required property var entry
    required property var columns
    property bool unfolded: false
    // folded columns show once the user asked for them or one of them has a value
    readonly property bool wantsUnfolded: unfolded || columns.some(column => column.folded && (entry[column.name] ?? "") !== "")
    readonly property real titleWidth: 96
    // how far a folded column is indented under its button
    readonly property real foldIndent: Theme.space.l

    Repeater {
        model: body.columns
        Column {
            id: cell
            required property var modelData
            width: body.width

            Button {
                visible: cell.modelData.foldTitle !== ""
                height: visible ? implicitHeight : 0
                flat: true
                icon.source: "image://icon/" + (body.wantsUnfolded ? "chevron-down" : "chevron-right")
                text: cell.modelData.foldTitle
                ToolTip.visible: hovered
                ToolTip.text: cell.modelData.foldTip
                onClicked: body.unfolded = !body.unfolded
            }
            Reveal {
                width: parent.width
                shown: !cell.modelData.folded || body.wantsUnfolded
                NestedOptionRow {
                    x: cell.modelData.folded ? body.foldIndent : 0
                    width: parent.width - x
                    form: body.field.form
                    spec: cell.modelData
                    titleWidth: body.titleWidth - x
                    suggestKey: body.field.spec.suggestKeys[cell.modelData.name] ?? ""
                    suggestLine: body.entry
                    cellValue: body.entry[cell.modelData.name]
                    cellPlaceholder: body.field.spec.columnPlaceholders[cell.modelData.name] ?? ""
                    onValueEdited: value => body.field.put(body.position, cell.modelData.name, value)
                    onPicked: (value, extra) => { if (body.field.pick(body.position, extra)) body.unfolded = true }
                }
            }
        }
    }
}
