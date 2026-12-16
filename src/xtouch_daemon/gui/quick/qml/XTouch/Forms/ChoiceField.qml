// A choice from a list that opens inside the window; each line says what it means while the mouse rests on it. An
// option the file may leave out has an entry for that first (`unsetText`, e.g. "default: dips"): it is chosen while
// the option is not set, and picking it removes the option; picking "dips" itself writes it. Without that entry, while
// none is chosen, the field shows what is taken then (the placeholder) in gray.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: field
    focusTarget: combo
    // the words of the choices and what each means; the owner of a bound part gives its own
    property var choices: row.spec.choices
    property var meanings: row.spec.meanings
    // the entry that leaves the option out; "" for none (the owner of a bound part has its own words)
    property string unsetText: row.unsetText ?? ""
    readonly property int offset: unsetText !== "" ? 1 : 0
    readonly property var entries: offset ? [unsetText].concat(choices) : choices
    property var current: offset ? row.value : shown
    readonly property real minWidth: 160
    readonly property string unsetTip: "Leaves it out of the file: the default applies, also when a new version changes it"
    signal chosen(string value)
    // a choice is a value of the option unless the owner of a bound part decides otherwise
    onChosen: value => commit(value)

    implicitHeight: combo.implicitHeight
    // as wide as the box is drawn: at least `minWidth`, so a button beside it in a row starts after it
    implicitWidth: combo.width

    ComboBox {
        id: combo
        objectName: "choice_" + field.row.spec.name
        width: Math.max(field.minWidth, implicitWidth)
        model: field.entries
        problem: field.problem
        displayText: currentIndex < 0 ? field.placeholder : currentText
        onActivated: index => {
            if (index < field.offset) field.commit(null)
            else field.chosen(field.choices[index - field.offset])
        }

        contentItem: Text {
            leftPadding: 0
            text: combo.displayText
            font: combo.font
            // not set: what applies then, in gray
            color: combo.currentIndex < field.offset ? Theme.colors.placeholder : Theme.colors.text
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }

        delegate: ItemDelegate {
            id: item
            required property var modelData
            required property int index
            objectName: index < field.offset ? "choice_item_unset" : "choice_item_" + modelData
            width: ListView.view.width
            text: modelData
            font.weight: combo.currentIndex === index ? Font.DemiBold : Font.Normal
            highlighted: combo.highlightedIndex === index
            readonly property string meaning: index < field.offset ? field.unsetTip : field.meanings[modelData] ?? ""
            ToolTip.visible: hovered && meaning !== ""
            ToolTip.text: meaning
        }
    }

    Binding {
        target: combo
        property: "currentIndex"
        value: field.offset && (field.current === null || field.current === undefined) ? 0 : field.choices.indexOf(field.current) + field.offset
        restoreMode: Binding.RestoreNone
    }
}
