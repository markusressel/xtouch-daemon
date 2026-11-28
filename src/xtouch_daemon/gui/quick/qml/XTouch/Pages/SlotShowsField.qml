// The field Shows of the inspector: what the candidate shows, typed (a channel, a pool or `-`) or picked from the
// list, whose headers (the kinds of channels and the pools) can't be picked. `committed(text)` says what the user
// ended up with, once, and only when it differs from what the candidate shows now. `focusAndSelect()` is for F2.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

ComboBox {
    id: shows
    // the inspector's map (`slots.inspector`): `shows`, `showChoices` and `showTip`
    required property var info
    // what the candidate shows now
    readonly property string current: info.shows
    signal committed(string text)

    editable: true
    model: info.showChoices
    textRole: "text"
    ToolTip.visible: hovered
    ToolTip.delay: Theme.tipDelayLong
    ToolTip.text: info.showTip

    function focusAndSelect() {
        forceActiveFocus()
        contentItem.selectAll()
    }

    // `editText` is the text the user is typing, not bound to anything: it keeps what was typed when another candidate
    // is picked (or the file changes), so it is set to what the candidate shows by hand. The list follows it.
    function sync() {
        editText = current
        currentIndex = find(current)
    }
    // typed, picked or left with the focus: a text that is what the candidate shows already is no edit
    function commit(text) {
        if (text !== current)
            committed(text)
    }

    onCurrentChanged: sync()
    onModelChanged: sync()
    Component.onCompleted: sync()
    onActivated: index => commit(model[index].text)
    onAccepted: commit(editText)
    onActiveFocusChanged: if (!activeFocus) commit(editText)

    delegate: ItemDelegate {
        id: choice
        required property var modelData
        required property int index
        width: ListView.view.width
        text: modelData.text
        enabled: !modelData.header
        font.bold: modelData.header
        highlighted: shows.highlightedIndex === index
    }
}
