// A part of a strip that can be bound: its words as without bindings (a choice, a switch or colors), and a button that
// binds it to Home Assistant, to one of its entities, to a program of your own or to a custom channel. Bound to a
// program or an entity, the options of that show below the field, each a row of its own.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: field
    readonly property string mode: row.info.mode
    readonly property bool inWords: row.info.inWords
    // the options of the program and of the entity as they were last: binding to one again brings them back
    property var kept: form.bindKept({}, "words", {})
    readonly property real wordsColorWidth: 300
    readonly property real channelWidth: 180
    // the column of the names of the options of a program or an entity
    readonly property real optionsTitleWidth: 88
    readonly property var table: row.value !== null && typeof row.value === "object" ? row.value : ({})

    implicitHeight: column.implicitHeight

    Component.onCompleted: kept = form.bindKept(kept, mode, table)
    Connections {
        target: field.row
        function onValueChanged() { field.kept = field.form.bindKept(field.kept, field.mode, field.table) }
    }

    function bind(next) {
        commit(form.bindValue(spec.name, next, kept))
    }

    // an option of the program set (`null`: removed)
    function put(name, value) {
        const next = Object.assign({}, table)
        if (value === null) delete next[name]
        else next[name] = value
        commit(next)
    }

    Column {
        id: column
        width: parent.width
        spacing: Theme.space.xs

        Row {
            spacing: Theme.space.xs
            height: Theme.controlHeight

            ChoiceField {
                id: words
                visible: field.spec.base === "choice" && field.inWords
                row: field.row
                current: field.row.info.word
            }
            SwitchField {
                visible: field.spec.base === "switch" && field.inWords
                row: field.row
            }
            ColorField {
                visible: field.spec.base === "color" && field.inWords
                width: field.wordsColorWidth
                row: field.row
                current: field.row.info.word
            }
            Label {
                visible: field.spec.base === "" && field.inWords
                anchors.verticalCenter: parent.verticalCenter
                text: field.row.value === null ? field.form.tools.words.notBound : ""
                color: Theme.colors.text_muted
            }
            TypedChoice {
                id: channel
                visible: field.mode === "channel"
                width: field.channelWidth
                objectName: "channel_" + field.spec.name
                tools: field.form.tools
                items: field.row.info.channels.map(name => ({ text: name, meaning: "" }))
                text: field.mode === "channel" ? (field.table.channel ?? "") : ""
                placeholder: field.form.tools.words.customChannel
                toolTip: "The `custom` channel whose value it sets"
                commitOnFinish: true
                onEdited: text => { if (field.mode === "channel" && text.trim() !== (field.table.channel ?? "")) field.commit({ channel: text.trim() }) }
                onPickedItem: text => field.commit({ channel: text })
            }
            ToolButton {
                id: bind
                objectName: "bind_" + field.spec.name
                visible: field.spec.modes.length > 1
                icon.source: "image://icon/link-variant"
                text: field.row.info.bindTitle
                display: text !== "" ? AbstractButton.TextBesideIcon : AbstractButton.IconOnly
                ToolTip.visible: hovered
                ToolTip.text: field.row.info.bindTip
                onClicked: menu.popup(0, bind.height)
                Menu {
                    id: menu
                    // an Instantiator, not a Repeater: a Menu keeps a list of its items, which a Repeater's items
                    // leave in an order of their own when the window closes (Qt warns that it can't stack them)
                    Instantiator {
                        model: field.spec.modes
                        onObjectAdded: (index, entry) => menu.insertItem(index, entry)
                        onObjectRemoved: (index, entry) => menu.removeItem(entry)
                        delegate: MenuItem {
                            required property var modelData
                            objectName: "bind_to_" + modelData.mode
                            text: modelData.title
                            checkable: true
                            checked: field.mode === modelData.mode
                            // "Not bound" shows while there is something to unbind
                            visible: modelData.mode !== "words" || field.row.value !== null
                            height: visible ? implicitHeight : 0
                            onTriggered: field.bind(modelData.mode)
                        }
                    }
                }
            }
        }

        Reveal {
            width: parent.width
            shown: field.mode === "program"
            Column {
                x: Theme.space.m
                width: parent.width - x
                HelpLabel { width: parent.width; text: field.form.tools.help(field.spec.binding, Theme.mode, "", ""); bottomPadding: Theme.space.xs }
                Repeater {
                    model: field.spec.columns
                    // the watch or the poll is one column (`feed`); `every` shows for a poll only
                    Reveal {
                        id: cell
                        required property var modelData
                        readonly property bool feed: modelData.kind === "feed"
                        width: parent.width
                        shown: !(field.row.info.hidden ?? []).includes(modelData.name)
                        NestedOptionRow {
                            width: parent.width
                            form: field.form
                            spec: cell.modelData
                            titleWidth: field.optionsTitleWidth
                            start: () => field.form.programStart(cell.modelData.name, field.table)
                            cellValue: cell.feed ? field.row.info.feed : field.table[cell.modelData.name]
                            // the help of the kind picked: what the part does with its lines
                            cellHelp: cell.feed ? (field.row.info.feed.help ?? "") : ""
                            cellPlaceholder: cell.modelData.required ? "" : (field.spec.columnPlaceholders[cell.modelData.name] ?? "")
                            cellProblems: (cell.feed
                                ? [...(field.row.info.nested.watch ?? []), ...(field.row.info.nested.poll ?? [])]
                                : (field.row.info.nested[cell.modelData.name] ?? [])).join("\n")
                            onValueEdited: value => {
                                if (cell.feed) field.commit(field.form.tools.withFeed(field.table, value.kind, value.line))
                                else field.put(cell.modelData.name, value)
                            }
                        }
                    }
                }
            }
        }

        Reveal {
            width: parent.width
            shown: field.mode === "entity"
            Item {
                width: parent.width
                height: entity.height
                EntityTable {
                    id: entity
                    x: Theme.space.m
                    width: parent.width - x
                    form: field.form
                    columns: field.spec.tableColumns
                    marker: field.spec.tableMarker
                    sets: field.spec.tableSets
                    intro: field.spec.tableHelp
                    value: field.mode === "entity" ? field.table : field.kept.entity
                    problems: field.row.info.nested
                    titleWidth: field.optionsTitleWidth
                    onChanged: table => field.commit(table)
                }
            }
        }
    }
}
