// A button of a strip (or of `[controls]`): what a press does, what a hold does and what its LED shows, each a list of
// what it can be, also typed (`mode:gaming`, `run: prog arg`, `service: light.toggle`). Unset, each shows what the strip
// type does (its placeholder). A service of Home Assistant a press calls and an entity an LED shows have their options
// below the list. The texts of the parts are kept here; what they are for the file is decided by the form.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: field
    readonly property string name: spec.name
    // what each part says as typed, and the tables of the parts that are programs, services or entities
    property var texts: ({})
    property var kept: ({})
    // the column of the titles of the parts, and the one of the names of the options of a table
    readonly property real partTitleWidth: 56
    readonly property real tableTitleWidth: 80
    readonly property real minListWidth: 180
    readonly property real maxListWidth: 320
    readonly property var view: form.buttonView(name, texts, kept)

    implicitHeight: column.implicitHeight

    function load() {
        const loaded = form.buttonLoad(name, row.value)
        texts = loaded.texts
        kept = loaded.kept
    }

    function show() {
        // a value that is what the texts make is one of ours: the texts stay as typed
        if (!form.buttonShows(name, texts, kept, row.value)) load()
    }

    Component.onCompleted: load()
    Connections {
        target: field.row
        function onValueChanged() { field.show() }
    }

    function setText(part, text) {
        texts = Object.assign({}, texts, { [part]: text })
        send()
    }

    function setTable(part, table) {
        kept = Object.assign({}, kept, { [part]: table })
        texts = Object.assign({}, texts, { [part]: form.tools.programText(table) })
        send()
    }

    function send() {
        const made = form.buttonEdit(name, texts, kept)
        kept = made.kept
        commit(made.isNone ? null : made.value)
    }

    Column {
        id: column
        width: parent.width
        spacing: Theme.space.xs

        Repeater {
            model: field.view.parts
            Column {
                id: part
                required property var modelData
                required property int index
                width: column.width
                spacing: Theme.space.xs
                Row {
                    spacing: Theme.space.s
                    Label {
                        width: field.partTitleWidth
                        height: Theme.controlHeight
                        verticalAlignment: Text.AlignVCenter
                        text: part.modelData.title
                    }
                    TypedChoice {
                        tools: field.form.tools
                        objectName: "button_" + field.name + "_" + part.modelData.name
                        width: Math.max(field.minListWidth, Math.min(field.maxListWidth, column.width - field.partTitleWidth - Theme.space.s))
                        items: part.modelData.items
                        typed: part.modelData.editable
                        text: field.texts[part.modelData.name] ?? ""
                        placeholder: part.modelData.placeholder
                        toolTip: part.modelData.tip
                        problem: field.problem
                        onEdited: text => field.setText(part.modelData.name, text)
                    }
                }
                Reveal {
                    width: parent.width
                    shown: !!part.modelData.table
                    Item {
                        width: parent.width
                        height: table.height
                        EntityTable {
                            id: table
                            x: field.partTitleWidth + Theme.space.s
                            width: parent.width - x
                            form: field.form
                            columns: part.modelData.tableColumns
                            marker: part.modelData.marker
                            sets: part.modelData.tableSets
                            value: part.modelData.table ?? {}
                            titleWidth: field.tableTitleWidth
                            onChanged: table => field.setTable(part.modelData.name, table)
                        }
                    }
                }
            }
        }

        Reveal {
            width: parent.width
            shown: field.view.meaning !== ""
            HelpLabel {
                objectName: "meaning_" + field.name
                width: parent.width
                text: field.form.tools.help(field.view.meaning, Theme.mode, "", "")
            }
        }
    }
}
