// A command as one line, as in a shell: the program, then its arguments, quotes around an argument with spaces
// (`notify-send 'Volume {value}'`). The program shows bold, the placeholders in the accent, mistakes underlined (a
// quote that is never closed, a placeholder the command can't take). A `{` offers the placeholders it can take
// (Ctrl+Space offers them at any time). Enter or leaving the field writes it. A `TextEdit` with a highlighter of its
// document, see `forms/command_field.py`.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
import XTouch.Commands

Item {
    id: field
    // the line in the file; edits show until they are written (`committed`)
    property string shownText
    property var placeholders: []
    property string placeholder
    // a problem from elsewhere (the file's), besides the one of the line
    property bool problem: false
    property string editName: ""
    // off inside the frame of another field (`ProgramChoice`), which draws it
    property bool framed: true
    readonly property string problemText: helper.problem
    readonly property alias editor: edit
    signal committed(string text)

    implicitHeight: Theme.controlHeight
    implicitWidth: 200

    function save() {
        if (edit.text !== shownText)
            field.committed(edit.text)
    }

    onShownTextChanged: if (!edit.activeFocus && edit.text !== shownText) edit.text = shownText
    Component.onCompleted: edit.text = shownText

    Rectangle {
        visible: field.framed
        anchors.fill: parent
        radius: Theme.radius.medium
        color: Theme.colors.sunken
        border.width: edit.activeFocus || field.problem || field.problemText !== "" ? Theme.focusWidth : 1
        border.color: field.problem || field.problemText !== "" ? Theme.colors.error
            : edit.activeFocus ? Theme.colors.accent
            : hover.hovered ? Theme.colors.text_muted : Theme.colors.control_border
        Behavior on border.color { ColorFade {} }
    }
    HoverHandler { id: hover; cursorShape: Qt.IBeamCursor }

    Flickable {
        id: scroller
        x: Theme.space.s
        width: parent.width - 2 * Theme.space.s
        height: parent.height
        contentWidth: edit.contentWidth
        contentHeight: height
        clip: true
        interactive: false
        // the cursor stays in sight while typing; the start shows while the field is not edited
        function follow(rect) {
            if (contentX >= rect.x) contentX = rect.x
            else if (contentX + width <= rect.x + rect.width) contentX = rect.x + rect.width - width
        }

        TextEdit {
            id: edit
            objectName: field.editName
            width: Math.max(scroller.width, contentWidth)
            height: scroller.height
            verticalAlignment: TextEdit.AlignVCenter
            wrapMode: TextEdit.NoWrap
            color: Theme.colors.text
            selectionColor: Theme.colors.accent
            selectedTextColor: Theme.colors.on_accent
            selectByMouse: true
            font.family: "monospace"
            font.pointSize: Theme.fontSize.body
            textFormat: TextEdit.PlainText
            onCursorRectangleChanged: scroller.follow(cursorRectangle)

            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: edit.text === "" && !edit.preeditText
                text: field.placeholder
                color: Theme.colors.placeholder
                font: edit.font
            }

            onActiveFocusChanged: {
                if (activeFocus) return
                field.save()
                scroller.contentX = 0
            }
            onTextChanged: Qt.callLater(() => { if (activeFocus) offer(false) })  // the cursor moves after the text
            // Enter writes the line (or picks the placeholder offered); Tab moves on, Escape closes the list
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Space && (event.modifiers & Qt.ControlModifier)) {
                    offer(true)
                    event.accepted = true
                } else if (suggestions.handleKey(event)) {
                    event.accepted = true
                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                    field.save()
                    event.accepted = true
                } else if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) {
                    field.save()
                    const next = field.nextItemInFocusChain(event.key === Qt.Key_Tab)
                    if (next)
                        next.forceActiveFocus(Qt.TabFocusReason)
                    event.accepted = true
                }
            }

            // offers the placeholders for a `{` before the cursor; all of them for Ctrl+Space (`always`)
            function offer(always) {
                suggestions.always = always
                suggestions.refresh(edit.text)
            }

            // puts `word` in place of the placeholder being typed, so Ctrl+Z takes it back
            function complete(word) {
                const typed = helper.partialLength(edit.text, edit.cursorPosition)
                const at = edit.cursorPosition
                edit.remove(at - typed, at)
                edit.insert(at - typed, word)
            }
        }
    }

    CommandHelper {
        id: helper
        document: edit.textDocument
        placeholders: field.placeholders
        colors: Theme.colors
    }

    SuggestionList {
        id: suggestions
        field: edit
        property bool always: false
        provider: text => ({
            rows: (always ? field.placeholders.map(name => "{" + name + "}") : helper.offer(edit.text, edit.cursorPosition))
                .map(word => ({ value: word, html: "", tip: "", forget: false, icon: "" })),
            empty: ""
        })
        listWidth: 160
        fillsField: false
        preselects: true
        anchorX: Math.min(scroller.x + edit.cursorRectangle.x - scroller.contentX, field.width - width)
        onPicked: word => edit.complete(word)
    }

    ToolTip.visible: hover.hovered && !suggestions.opened && field.problemText !== ""
    ToolTip.delay: Theme.tipDelayLong
    ToolTip.text: field.problemText
}
