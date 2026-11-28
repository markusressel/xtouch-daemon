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

    nested: true
    info: ({
        value: cellValue ?? null,
        placeholder: cellPlaceholder,
        problems: cellProblems,
        resettable: false,
    })
}
