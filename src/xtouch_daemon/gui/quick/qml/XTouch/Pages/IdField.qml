// The id of an entry in a field: it shows `idText` (while it is not being typed in), marks a `reason` and says it in its
// tip, and tells what was typed with `renamed` once it is done. `focusAll()` gives it the focus with its text selected.
import QtQuick
import QtQuick.Controls
import XTouch

TextField {
    id: field
    property string idText
    // why the id typed can't be the id, "" while it can
    property string reason
    // what the id is for
    property string tip
    signal renamed(string name)

    function focusAll() {
        forceActiveFocus()
        selectAll()
    }

    problem: reason !== ""
    text: idText
    onEditingFinished: renamed(text)
    ToolTip.visible: hovered
    ToolTip.text: reason !== "" ? reason : tip
    // typing is not disturbed: the text follows the entry only while the field has no focus
    Binding { target: field; property: "text"; value: field.idText; when: !field.activeFocus; restoreMode: Binding.RestoreNone }
}
