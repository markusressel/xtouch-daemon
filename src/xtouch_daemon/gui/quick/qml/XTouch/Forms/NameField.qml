// A text of an option (a name, a secret, a file, the data of a service): its placeholder shows the default; the
// suggestions of the sound server, the voice chat or Home Assistant open under it while it has the focus (the field
// keeps it), and a secret hides itself behind an eye, a file has a button to pick it.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: field
    focusTarget: edit
    readonly property string kind: spec.kind
    readonly property bool suggests: row.suggestKey !== ""
    // what is in the file: the default is the placeholder, not the text
    readonly property string shownText: kind === "data" ? row.form.tools.dataText(row.value) : typeof row.value === "string" ? row.value : ""

    implicitHeight: edit.implicitHeight

    SuggestingTextField {
        id: edit
        objectName: "field_" + field.spec.name
        anchors { left: parent.left; right: buttons.left; rightMargin: buttons.width > 0 ? Theme.space.xs : 0; verticalCenter: parent.verticalCenter }
        placeholderText: field.placeholder
        maximumLength: field.spec.maxLength ?? 32767
        echoMode: field.kind === "secret" && !eye.checked ? TextInput.Password : TextInput.Normal
        problem: field.problem
        suggesting: field.suggests
        followsValue: field.row.suggestKey.startsWith("@")
        changes: field.form.tools
        provider: text => field.form.suggestions(field.row.suggestKey, field.row.suggestLine, text, Theme.mode)
        onTextEdited: field.commit(field.kind === "data" ? field.form.tools.parseData(text) : text)
        onPicked: value => {
            text = value
            const extra = field.form.picked(field.row.suggestKey, field.row.suggestLine, value)
            field.commit(value)
            field.row.picked(value, extra)
        }
        onForgotten: value => {
            field.form.forget(field.row.suggestKey, field.row.suggestLine, value)
            refresh()
        }
    }

    Binding { target: edit; property: "text"; value: field.shownText; restoreMode: Binding.RestoreNone }

    Row {
        id: buttons
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        spacing: Theme.space.xs
        IconButton {
            id: eye
            visible: field.kind === "secret"
            iconName: checked ? "eye-off" : "eye"
            tip: checked ? field.form.tools.words.hideSecret : field.form.tools.words.showSecret
            checkable: true
        }
        IconButton {
            visible: field.kind === "path"
            iconName: "folder-open"
            tip: "Choose the file"
            onClicked: {
                const path = field.form.tools.chooseFile("Choose " + field.spec.title.toLowerCase(), edit.text || edit.placeholderText || "~")
                if (path !== "") { edit.text = path; field.commit(path) }
            }
        }
    }
}
