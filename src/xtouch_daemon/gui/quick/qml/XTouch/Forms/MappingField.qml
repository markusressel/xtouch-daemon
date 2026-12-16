// Names and their numbers (`[boost] outputs`: the decibels of each output): a row per name, with the name (the
// outputs or inputs there are open under it), its number and a trash can; "Add" adds a row that is in the file only
// once it has a name. What the rows write is decided by the tools of the form (`gui/domain/mapping.py`): the first row
// of a name wins, a later one shows as a problem.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: field
    // the rows as the user sees them: the file's, and those still without a name
    property var draft: []
    readonly property var rows: form.tools.mappingSynced(draft, shown ?? [])
    readonly property var duplicates: form.tools.mappingDuplicates(rows)
    // the model of the list: an int that changes only with the count, so a row typed in keeps its item (and focus)
    readonly property int rowCount: rows.length
    readonly property real low: spec.minimum ?? 0
    readonly property real high: spec.maximum ?? 1000000
    readonly property bool integer: spec.kind === "integer"

    implicitHeight: column.implicitHeight
    focusTarget: list.count > 0 ? null : addButton

    // the file first, then the draft: the other way round, the draft would not match the file for a moment, and the
    // rows (with the one typed in) would be made anew from the file
    function apply(changed) {
        commit(form.tools.mappingWritten(changed))
        draft = changed
    }

    function put(index, key, value) {
        apply(form.tools.mappingPut(rows, index, key, value))
    }

    function add() {
        draft = form.tools.mappingAdd(rows, low)
        Qt.callLater(() => { const row = list.itemAtIndex(list.count - 1); if (row) row.focusName() })
    }

    function format(value) {
        return typeof value === "number" ? String(Math.round(value * 10) / 10) : ""
    }

    Column {
        id: column
        width: parent.width
        spacing: Theme.space.xs

        AnimatedList {
            id: list
            width: parent.width
            spacing: Theme.space.xs
            model: field.rowCount

            delegate: Item {
                id: line
                required property int index
                readonly property var entry: field.rows[index] ?? ({})
                width: ListView.view.width
                height: Theme.controlHeight

                function focusName() { name.forceActiveFocus() }

                SuggestingTextField {
                    id: name
                    objectName: "mapping_name_" + field.spec.name + "_" + line.index
                    anchors { left: parent.left; right: number.left; rightMargin: Theme.space.xs; verticalCenter: parent.verticalCenter }
                    placeholderText: "Node name or description"
                    problem: field.duplicates[line.index] === true
                    suggesting: field.row.suggestKey !== ""
                    changes: field.form.tools
                    provider: text => field.form.suggestions(field.row.suggestKey, ({}), text, Theme.mode)
                    onTextEdited: field.put(line.index, "name", text)
                    onPicked: value => { text = value; field.put(line.index, "name", value) }
                }
                Binding { target: name; property: "text"; value: line.entry.name ?? ""; when: !name.activeFocus; restoreMode: Binding.RestoreNone }

                TextField {
                    id: number
                    objectName: "mapping_number_" + field.spec.name + "_" + line.index
                    width: Theme.controlHeight * 3
                    anchors { right: stepper.left; rightMargin: Theme.space.xs; verticalCenter: parent.verticalCenter }
                    validator: DoubleValidator {
                        bottom: field.low
                        top: field.high
                        decimals: field.integer ? 0 : 1
                        notation: DoubleValidator.StandardNotation
                        locale: "C"
                    }
                    inputMethodHints: Qt.ImhFormattedNumbersOnly
                    onTextEdited: if (acceptableInput) field.put(line.index, "number", Number(text))
                    onEditingFinished: text = field.format(line.entry.number)
                    Keys.onUpPressed: line.step(1)
                    Keys.onDownPressed: line.step(-1)
                }
                Binding { target: number; property: "text"; value: field.format(line.entry.number); when: !number.activeFocus; restoreMode: Binding.RestoreNone }

                function step(direction) {
                    const now = typeof entry.number === "number" ? entry.number : field.low
                    const next = Math.max(field.low, Math.min(field.high, Math.round(now + direction)))
                    field.put(index, "number", next)
                    if (number.activeFocus) number.text = field.format(next)
                }

                Row {
                    id: stepper
                    anchors { right: remove.left; rightMargin: Theme.space.xs; verticalCenter: parent.verticalCenter }
                    IconButton { iconName: "minus"; tip: "Less"; focusPolicy: Qt.NoFocus; onClicked: line.step(-1) }
                    IconButton { iconName: "plus"; tip: "More"; focusPolicy: Qt.NoFocus; onClicked: line.step(1) }
                }
                IconButton {
                    id: remove
                    objectName: "mapping_remove_" + field.spec.name + "_" + line.index
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    iconName: "delete-outline"
                    tip: "Remove"
                    onClicked: field.apply(field.form.tools.mappingRemove(field.rows, line.index))
                }
            }
        }

        // a second row with a name: the file keeps only the first
        Reveal {
            width: parent.width
            shown: field.duplicates.indexOf(true) >= 0
            FadeText {
                objectName: "mapping_duplicate_" + field.spec.name
                width: parent.width
                wrapMode: Text.Wrap
                color: Theme.colors.error
                text: "Two rows have the same name: only the first counts."
            }
        }

        Button {
            id: addButton
            objectName: "add_" + field.spec.name
            icon.source: "image://icon/plus"
            text: "Add"
            onClicked: field.add()
        }
    }
}
