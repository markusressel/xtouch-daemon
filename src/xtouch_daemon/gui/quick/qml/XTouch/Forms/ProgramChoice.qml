// A part of a button that runs or watches a program, in one field: its kind at the start (`run`, `launch`, `watch`,
// `poll`), which opens the list of everything the part can be, and the command line after it (`CommandLine`, without
// a frame of its own). Picking another program keeps the line; picking something else makes the part that instead.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: field
    // the kind of program and its command line
    property string kind
    property string line
    property var placeholders: []
    // what the list offers ([{ text, meaning }]) and the `tools` of the form, which make its lines
    property var items: []
    required property QtObject tools
    property bool problem: false
    property string toolTip: ""
    // the names of the kind and of the line, for the tests and the problems
    property string kindName: ""
    property string lineName: ""
    readonly property alias editor: command.editor
    signal picked(string text)
    signal committed(string line)

    implicitHeight: Theme.controlHeight
    implicitWidth: 360

    FieldFrame {
        anchors.fill: parent
        problem: field.problem || command.problemText !== ""
        focused: kind.activeFocus || command.editor.activeFocus
        hovered: hover.hovered
    }
    HoverHandler { id: hover }

    // the kind: a click (or Space, Enter, Down) opens the list
    FocusScope {
        id: kind
        objectName: field.kindName
        readonly property string text: field.kind + ":"
        width: kindRow.implicitWidth + 2 * Theme.space.s
        height: parent.height
        activeFocusOnTab: true

        Row {
            id: kindRow
            anchors.centerIn: parent
            spacing: Theme.space.xs
            Label {
                objectName: field.kindName !== "" ? field.kindName + "_label" : ""
                anchors.verticalCenter: parent.verticalCenter
                text: field.kind
                color: Theme.colors.text
            }
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "chevron-down"
                color: Theme.colors.text_muted
                rotation: list.opened ? 180 : 0
                Behavior on rotation { ResizeAnimation {} }
            }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: kind.open()
        }
        ToolTip.visible: kindHover.hovered && field.toolTip !== "" && !list.opened
        ToolTip.text: field.toolTip
        HoverHandler { id: kindHover }

        function open() {
            forceActiveFocus()
            list.refresh("")
        }

        Keys.onPressed: event => {
            if (list.handleKey(event)) {
                event.accepted = true
            } else if ([Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Down].includes(event.key)) {
                open()
                event.accepted = true
            }
        }
    }

    Rectangle {
        id: separator
        x: kind.width
        width: 1
        height: parent.height - 2 * Theme.space.xs
        anchors.verticalCenter: parent.verticalCenter
        color: Theme.colors.control_border
    }

    CommandLine {
        id: command
        x: separator.x + separator.width
        width: parent.width - x
        height: parent.height
        framed: false
        editName: field.lineName
        shownText: field.line
        placeholders: field.placeholders
        placeholder: "the program, then its arguments"
        onCommitted: text => field.committed(text)
    }

    SuggestionList {
        id: list
        field: kind
        provider: text => field.tools.choiceLines(field.items, Theme.mode)
        fillsField: false
        onPicked: value => field.picked(value)
    }
}
