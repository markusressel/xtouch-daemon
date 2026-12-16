// One option of a form: its name, the field for its kind, its help and its problems. The name is left of the field in a
// column the rows of a form share, or above it where the row is too narrow for both. It is the same row for every
// option, and for the columns of a table or a binding inside a field: `spec` says what the option is (see
// `forms/model.py`), `info` what it shows now (`value`, `placeholder`, `problems`, ...); an edit is `valueEdited`.
//
// The field of a kind is a `FieldBase` in the file `fieldFiles` names. A field that holds rows of its own (tables,
// buttons, bindings) is loaded by its file like the others: a row inside a row would be a cycle of types otherwise.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: option

    required property QtObject form
    property var spec: ({})
    property var info: ({})
    // the width of the column of names, or of the names of a nested row
    property real titleWidth: 144
    // a row inside a field (a column of a table or a binding): its reset button takes no room while it has no use
    property bool nested: false
    // what the field suggests (`forms/suggestions.py` knows the keys); "" for nothing
    property string suggestKey: ""
    // the table the row is a column of, for the suggestions that depend on its other columns
    property var suggestLine: ({})
    // a function that gives the number a step up from "not set" starts at; null starts at the minimum
    property var start: null
    // a line of help that comes with a button to the settings (`settings`)
    property string hint: ""
    property string helpHtml: form.tools.help(info.help || spec.help || "", Theme.mode, spec.link ?? "", info.helpDefault ?? spec.defaultText ?? "")
    // the user wrote a new value, `null` for "not set"
    signal valueEdited(var value)
    signal resetRequested()
    // a suggestion was picked: its value and what the form knows about it besides (`extra`, e.g. its sound card)
    signal picked(string value, var extra)
    // the button of the `hint` was clicked
    signal settings()

    readonly property string kind: spec.kind ?? "text"
    readonly property var value: info.value === undefined ? null : info.value
    readonly property var shown: {
        if (info.shown !== undefined) return info.shown
        const value = option.value
        return value === null ? (spec.default === undefined ? null : spec.default) : value
    }
    readonly property string placeholder: info.placeholder ?? ""
    // the entry of a choice that leaves the option out of the file (`default: dips`), the word beside an unset switch
    readonly property string unsetText: info.unsetText ?? ""
    readonly property string problems: info.problems ?? ""
    readonly property bool problem: problems !== ""
    readonly property bool tall: spec.tall ?? false
    // the file of the field of each kind: a new kind is a line here and its kind in `forms/model.py`
    readonly property var fieldFiles: ({
        text: "NameField.qml", secret: "NameField.qml", path: "NameField.qml", action: "NameField.qml", data: "NameField.qml",
        integer: "NumberField.qml", number: "NumberField.qml",
        switch: "SwitchField.qml",
        choice: "ChoiceField.qml",
        color: "ColorField.qml",
        list: "ChipsField.qml",
        command: "CommandField.qml",
        feed: "FeedField.qml",
        numbers: "NumbersField.qml",
        tables: "TablesField.qml",
        mapping: "MappingField.qml",
        button: "ButtonField.qml", claim: "ButtonField.qml",
        binding: "BindingField.qml",
    })
    readonly property string fieldFile: fieldFiles[kind] ?? ""
    // set once the row is complete: its kind and form come one by one while it is made
    property bool ready: false
    onFieldFileChanged: if (ready) loadField()
    // the field of the kind (a new one when the kind changes), or a warning for a kind without one; `setSource` gives
    // it its `row` before it is made, as its `required property` needs
    function loadField() {
        if (fieldFile === "") {
            console.warn("OptionRow: no field for the kind '" + kind + "' of " + spec.name)
            loader.setSource("")
        } else {
            loader.setSource(fieldFile, { row: option })
        }
    }
    // a margin both ways: the scroll bar that comes with a taller row must not switch it back
    property bool narrow: false
    // the row is narrow while the field would get less than this (and wide again with a little more)
    readonly property real fieldMinWidth: 320
    readonly property real narrowBelow: titleWidth + Theme.space.s + fieldMinWidth
    // the field gets no wider than this
    readonly property real widest: 640
    // the room of the reset button, a square as high as a control
    readonly property real resetWidth: Theme.controlHeight
    onWidthChanged: {
        if (!narrow && width < narrowBelow) narrow = true
        else if (narrow && width > narrowBelow + Theme.space.m) narrow = false
    }
    Component.onCompleted: { narrow = width < narrowBelow; ready = true; loadField() }

    // the field of the kind is made
    readonly property bool fieldReady: loader.item !== null
    // the field takes the keyboard focus (a problem leads here)
    function focusField() {
        if (loader.item) loader.item.focusField()
    }

    implicitHeight: column.implicitHeight + 2 * Theme.space.xs
    height: implicitHeight

    Column {
        id: column
        y: Theme.space.xs
        width: option.width
        spacing: Theme.space.xs

        Item {
            id: top
            width: parent.width
            readonly property real fieldX: option.narrow ? 0 : option.titleWidth + Theme.space.s
            readonly property real fieldWidth: Math.max(0, Math.min(option.narrow ? width : option.widest, width - fieldX) - option.resetWidth - Theme.space.xs)
            readonly property real titleHeight: title.visible ? title.implicitHeight : 0
            height: option.narrow
                ? titleHeight + (titleHeight > 0 ? Theme.space.xs : 0) + loader.height
                : Math.max(titleHeight, loader.height)

            Label {
                id: title
                objectName: "title_" + (option.spec.name ?? "")
                visible: (option.spec.titleText ?? "") !== ""
                x: 0
                y: option.tall || option.narrow ? 0 : (loader.height - implicitHeight) / 2
                width: option.narrow ? parent.width : option.titleWidth
                text: option.spec.titleText ?? ""
                // the icon of the option (the settings have them) stands before the name
                readonly property string iconName: option.spec.icon ?? ""
                leftPadding: iconName !== "" ? Theme.iconSize.medium + Theme.space.s : 0
                wrapMode: Text.Wrap
                color: Theme.colors.text
                HoverHandler { id: titleHover }
                ToolTip.visible: titleHover.hovered && (option.spec.titleTip ?? "") !== ""
                ToolTip.text: option.spec.titleTip ?? ""
                FontMetrics { id: titleMetrics; font: title.font }
                Icon {
                    objectName: "icon_" + (option.spec.name ?? "")
                    name: title.iconName
                    size: Theme.iconSize.medium
                    color: Theme.colors.text_muted
                    // in the middle of the first line
                    y: title.topPadding + (titleMetrics.height - height) / 2
                }
            }

            Loader {
                id: loader
                x: top.fieldX
                y: option.narrow && top.titleHeight > 0 ? top.titleHeight + Theme.space.xs : 0
                width: top.fieldWidth
                height: item ? item.implicitHeight : 0
            }

            // the reset button is made when the option first has something to reset; its room is there from the start
            Loader {
                id: reset
                x: loader.x + loader.width + Theme.space.xs
                y: option.tall || option.narrow ? loader.y : loader.y + Math.max(0, (loader.height - height) / 2)
                width: option.resetWidth
                active: false
                Binding on active { when: option.info.resettable === true; value: true; restoreMode: Binding.RestoreNone }
                sourceComponent: IconButton {
                    objectName: "reset_" + (option.spec.name ?? "")
                    width: option.resetWidth
                    iconName: option.info.resetIcon ?? "restore"
                    tip: option.info.resetTip ?? option.form.tools.words.resetTip
                    opacity: option.info.resettable ? 1 : 0
                    enabled: option.info.resettable === true
                    // a nested row keeps no room for a button it does not show
                    visible: opacity > 0 || !option.nested
                    Behavior on opacity { NumberFade {} }
                    onClicked: option.resetRequested()
                }
            }
        }

        OptionDetails {
            width: parent.width
            option: option
            resetWidth: option.resetWidth
        }
    }
}
