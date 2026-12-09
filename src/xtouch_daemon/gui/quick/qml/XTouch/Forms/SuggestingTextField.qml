// A text field with a list of suggestions under it (`SuggestionList`): the list opens while the field has the focus or
// is clicked, follows what is typed, takes the keys it needs and refreshes when what it suggests changes. `provider(text)`
// gives the lines (see `SuggestionList`); a pick is `picked(value)`, the Delete key on a line the form can forget is
// `forgotten(value)`; Backspace in the empty field is `backedOut()`. Without `suggesting` it is a plain text field.
import QtQuick
import QtQuick.Controls
import XTouch

TextField {
    id: edit
    property bool suggesting: true
    // the list narrows to what is typed: off where it lists everything (a choice that can also be typed)
    property bool refreshesWhileTyping: true
    property alias provider: list.provider
    property alias followsValue: list.followsValue
    // the object whose `suggestionsChanged` signal refreshes an open list (the `tools` of the form); none: it never does
    property QtObject changes: null
    readonly property alias suggestionList: list
    property alias listGap: list.gap
    // Down opens a closed list, as in a choice
    property bool opensWithDown: false
    signal picked(string value)
    signal forgotten(string value)
    signal backedOut()

    // the list is made again for what is in the field
    function refresh() {
        list.refresh(text)
    }

    onTextEdited: if (suggesting && refreshesWhileTyping) list.typing(text)
    // a text too long for the field shows its start while the field is not edited: a command shows its program
    onTextChanged: if (!activeFocus) cursorPosition = 0
    onActiveFocusChanged: {
        if (activeFocus && suggesting) list.opening(text)
        if (!activeFocus) cursorPosition = 0
    }
    onPressed: { forceActiveFocus(); if (suggesting) list.opening(text) }
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Backspace && length === 0 && !preeditText) { edit.backedOut(); event.accepted = true; return }
        if (!suggesting) return
        if (opensWithDown && event.key === Qt.Key_Down && !list.opened) { edit.refresh(); event.accepted = true }
        else if (list.handleKey(event)) event.accepted = true
    }

    SuggestionList {
        id: list
        field: edit
        onPicked: value => edit.picked(value)
        onForgotten: value => edit.forgotten(value)
    }
    Connections {
        target: edit.changes
        ignoreUnknownSignals: true
        function onSuggestionsChanged() { if (list.opened) edit.refresh() }
    }
}
