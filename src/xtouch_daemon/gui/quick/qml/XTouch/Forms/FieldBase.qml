// What every field of an option has in common (see `OptionRow`): the row it edits, what the row shows, and the one way
// to write a new value. A field sets `focusTarget` to the item that takes the keyboard focus when a problem leads to
// the option; a field without one (the colors) takes the focus itself.
import QtQuick

Item {
    id: field
    required property Item row
    readonly property var spec: row.spec
    readonly property QtObject form: row.form
    readonly property var shown: row.shown
    readonly property string placeholder: row.placeholder
    readonly property bool problem: row.problem
    property Item focusTarget: null

    // the user changed the value: `null` is "not set"
    function commit(value) {
        row.valueEdited(value)
    }

    // a problem leads here
    function focusField() {
        (focusTarget ?? field).forceActiveFocus()
    }
}
