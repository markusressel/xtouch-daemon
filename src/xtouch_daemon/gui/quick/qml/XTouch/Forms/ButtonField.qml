// A button of a strip (or of `[controls]`): what a press does, what a hold does and what its LED shows, each a list of
// what it can be, also typed (`mode:gaming`, `run: prog arg`, `service: light.toggle`). Unset, each shows what the strip
// type does (its placeholder). A program shows its kind in the list (`run:`) and its command line below it, in a
// `CommandLine`; a service of Home Assistant a press calls and an entity an LED shows have their options below the
// list. The texts of the parts are kept here; what they are for the file is decided by the form.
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
    // every part is as wide: a program's line needs room, and the parts line up
    readonly property real partWidth: Math.max(minListWidth, Math.min(2 * maxListWidth, column.width - partTitleWidth - Theme.space.s))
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

    // the command line of a part, once the parts show the program picked
    function focusCommand(name) {
        Qt.callLater(() => {
            const line = field.findChild("button_" + field.name + "_" + name + "_command")
            if (line) line.forceActiveFocus()
        })
    }

    function findChild(objectName) {
        const visit = item => {
            if (item.objectName === objectName) return item
            for (let at = 0; at < item.children.length; at++) {
                const found = visit(item.children[at])
                if (found) return found
            }
            return null
        }
        return visit(field)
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
                        id: choice
                        visible: part.modelData.program === ""
                        tools: field.form.tools
                        objectName: "button_" + field.name + "_" + part.modelData.name
                        width: field.partWidth
                        items: part.modelData.items
                        typed: part.modelData.editable
                        text: field.texts[part.modelData.name] ?? ""
                        placeholder: part.modelData.placeholder
                        toolTip: part.modelData.tip
                        problem: field.problem
                        // typing writes when the list is left: `run: prog` typed whole makes it a program
                        commitOnFinish: true
                        onEdited: text => field.setText(part.modelData.name, text)
                        // a program picked: its command line takes the keyboard (the parts may be made anew meanwhile)
                        onPickedItem: text => field.focusCommand(part.modelData.name)
                    }
                    // a program: its kind and its command line in one field
                    ProgramChoice {
                        visible: part.modelData.program !== ""
                        tools: field.form.tools
                        width: field.partWidth
                        kindName: "button_" + field.name + "_" + part.modelData.name + "_kind"
                        lineName: "button_" + field.name + "_" + part.modelData.name + "_command"
                        kind: part.modelData.program
                        line: part.modelData.line
                        placeholders: part.modelData.placeholders
                        items: part.modelData.items
                        toolTip: part.modelData.tip
                        problem: field.problem
                        // another program keeps the line, anything else replaces the program
                        onPicked: text => {
                            const kind = part.modelData.items.find(item => item.text === text)?.program ?? ""
                            field.setText(part.modelData.name, kind !== "" ? kind + ": " + part.modelData.line : text)
                        }
                        onCommitted: line => field.setText(part.modelData.name, part.modelData.program + ": " + line)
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
