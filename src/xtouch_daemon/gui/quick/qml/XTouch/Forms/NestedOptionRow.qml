// A column of a table or a binding inside a field: an `OptionRow` that is `nested` and has no reset button. The field
// that owns the table gives what the column shows (`cellValue`, `cellPlaceholder`, `cellProblems`) and takes an edit
// from `valueEdited`.
import QtQuick
import XTouch

OptionRow {
    // the value in the table, null or undefined for none
    property var cellValue: null
    property string cellPlaceholder: ""
    property string cellProblems: ""
    // help that depends on the value (the kind of a watch or a poll), instead of the column's
    property string cellHelp: ""

    nested: true
    info: ({
        value: cellValue ?? null,
        placeholder: cellPlaceholder,
        problems: cellProblems,
        resettable: false,
        help: cellHelp,
    })
}
