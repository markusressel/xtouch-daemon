// A command of an option or of a cell of a binding, as one line (`CommandLine`): the program, then its arguments,
// quoted as in a shell. A list in the file shows as the line that splits back into it.
import QtQuick
import XTouch

FieldBase {
    id: field
    focusTarget: line.editor

    implicitHeight: line.implicitHeight

    CommandLine {
        id: line
        width: parent.width
        editName: "command_" + field.spec.name
        // a cell of a binding gives its value as written: a list of arguments or one string
        shownText: field.form.tools.commandText(field.shown ?? null)
        placeholders: field.spec.placeholders ?? []
        placeholder: field.placeholder
        problem: field.problem
        onCommitted: text => field.commit(text)
    }
}
