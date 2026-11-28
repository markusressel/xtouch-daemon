// A field for a condition (`gaming and not present`): its words in the colors of what they are, mistakes underlined,
// and the words it can take offered under it while typing (Ctrl+Space offers them at any time). Enter or leaving the
// field commits (`committed`). It is a `TextEdit` with a highlighter of its document (see `slots_condition.py`).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
import XTouch.Forms
import XTouch.Slots

FocusScope {
    id: field
    property string text
    property string placeholder: "always"
    property bool present: true
    property var stateNames: []
    property var targets: []
    // the width of the list of words
    readonly property real listWidth: 200
    readonly property alias problem: helper.problem
    readonly property alias editor: edit
    signal committed(string text)

    implicitHeight: Theme.controlHeight
    implicitWidth: 200
    activeFocusOnTab: true

    function commit() {
        if (edit.text !== field.text)
            field.committed(edit.text)
    }

    onTextChanged: if (!edit.activeFocus && edit.text !== text) edit.text = text
    Component.onCompleted: edit.text = text

    Rectangle {
        anchors.fill: parent
        radius: Theme.radius.medium
        color: Theme.colors.sunken
        border.width: edit.activeFocus || helper.problem !== "" ? Theme.focusWidth : 1
        border.color: helper.problem !== "" ? Theme.colors.error
            : edit.activeFocus ? Theme.colors.accent
            : hover.hovered ? Theme.colors.text_muted : Theme.colors.control_border
        Behavior on border.color { ColorFade {} }
    }
    HoverHandler { id: hover }

    TextEdit {
        id: edit
        objectName: "condition_edit"
        x: Theme.space.s
        width: parent.width - 2 * Theme.space.s
        anchors.verticalCenter: parent.verticalCenter
        wrapMode: TextEdit.NoWrap
        color: Theme.colors.text
        selectionColor: Theme.colors.accent
        selectedTextColor: Theme.colors.on_accent
        selectByMouse: true
        clip: true
        font.pointSize: Theme.fontSize.body
        textFormat: TextEdit.PlainText

        Text {
            visible: edit.text === "" && !edit.preeditText
            text: field.placeholder
            color: Theme.colors.placeholder
            font: edit.font
        }

        focus: true
        onActiveFocusChanged: if (!activeFocus) field.commit()
        onTextChanged: Qt.callLater(() => { if (activeFocus) offer(false) })  // the cursor moves after the text
        // Enter and Tab pick the word offered while the list shows (the list takes its keys first); Escape closes it
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Space && (event.modifiers & Qt.ControlModifier)) {
                offer(true)
                event.accepted = true
            } else if (suggestions.handleKey(event)) {
                event.accepted = true
            } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                field.commit()
                event.accepted = true
            } else if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) {
                field.commit()
                const next = event.key === Qt.Key_Tab ? field.nextItemInFocusChain(true) : field.nextItemInFocusChain(false)
                if (next)
                    next.forceActiveFocus(Qt.TabFocusReason)
                event.accepted = true
            }
        }

        // offers the words for what is typed before the cursor, or all of them (`always`)
        function offer(always) {
            suggestions.always = always
            suggestions.refresh(edit.text)
        }

        // puts `word` in place of the one being typed: selected and typed over, so Ctrl+Z takes it back
        function complete(word) {
            const typed = helper.partialLength(edit.text, edit.cursorPosition)
            const at = edit.cursorPosition
            edit.select(at - typed, at)
            edit.remove(at - typed, at)
            edit.insert(at - typed, word)
        }
    }

    ConditionHelper {
        id: helper
        document: edit.textDocument
        present: field.present
        states: field.stateNames
        targets: field.targets
        colors: Theme.colors
    }

    SuggestionList {
        id: suggestions
        field: edit
        // the words come from the helper for the text before the cursor; Ctrl+Space (`always`) offers all of them
        property bool always: false
        provider: text => ({
            rows: helper.offer(edit.text, edit.cursorPosition, always).map(word => ({ value: word, html: "", tip: "", forget: false, icon: "" })),
            empty: ""
        })
        listWidth: field.listWidth
        fillsField: false
        preselects: true
        anchorX: Math.min(edit.cursorRectangle.x, field.width - width)
        onPicked: word => edit.complete(word)
    }

    ToolTip.visible: hover.hovered && !suggestions.opened
    ToolTip.delay: Theme.tipDelayLong
    ToolTip.text: helper.problem !== "" ? helper.problem : "States and modes with `and`, `or`, `not`, parentheses and `present`"
}
