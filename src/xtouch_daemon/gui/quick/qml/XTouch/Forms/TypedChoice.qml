// A text that can be picked from a list (what a press does: `launch`, `mode:gaming`, `run: ...`) or, with `typed` off,
// only picked. The list opens inside the window and says what each line means; typing narrows nothing: it lists all.
import QtQuick
import QtQuick.Controls.impl
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: field
    property var items: []                   // [{ text, meaning }]
    property string text
    property string placeholder
    property bool typed: true
    property bool problem: false
    // typing changes nothing until the field is left (a name that must be complete to count)
    property bool commitOnFinish: false
    // the `tools` of the form: it makes the lines of the list
    required property QtObject tools
    property string toolTip: ""
    property alias input: edit
    signal edited(string text)
    signal pickedItem(string text)

    implicitHeight: edit.implicitHeight
    implicitWidth: 180


    SuggestingTextField {
        id: edit
        objectName: field.objectName !== "" ? field.objectName + "_text" : ""
        anchors.fill: parent
        // without items (a label of your own) a plain text field: no chevron, no list
        rightPadding: chevron.visible ? chevron.width + Theme.space.s : leftPadding
        readOnly: !field.typed
        placeholderText: field.placeholder
        problem: field.problem
        ToolTip.visible: hovered && field.toolTip !== ""
        ToolTip.text: field.toolTip
        // typing narrows nothing: the list shows all
        refreshesWhileTyping: false
        opensWithDown: field.items.length > 0
        suggesting: field.items.length > 0
        provider: text => field.tools.choiceLines(field.items, Theme.mode)
        onTextEdited: if (!field.commitOnFinish) field.edited(text)
        onEditingFinished: if (field.commitOnFinish) field.edited(text)
        onPicked: value => {
            text = value
            field.pickedItem(value)
            field.edited(value)
        }
        Icon {
            id: chevron
            anchors { right: parent.right; rightMargin: Theme.space.s; verticalCenter: parent.verticalCenter }
            name: "chevron-down"
            visible: field.items.length > 0
            color: Theme.colors.text_muted
            rotation: edit.suggestionList.opened ? 180 : 0
            Behavior on rotation { ResizeAnimation {} }
        }
    }
    Binding { target: edit; property: "text"; value: field.text; restoreMode: Binding.RestoreNone }
}
