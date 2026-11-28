// The question or the note of the window (`Dialogs` of window/dialogs.py): a card over the dimmed window with a text and
// buttons. Esc is the button that rejects; the one that accepts has the focus and shows in the accent.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch

Popup {
    id: dialog
    required property QtObject dialogs
    // the widest the dialog gets, a card, not a page
    readonly property real maximumWidth: 460
    objectName: "dialog"

    parent: Overlay.overlay
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    anchors.centerIn: parent
    padding: Theme.space.l
    width: Math.min(maximumWidth, parent ? parent.width - 2 * Theme.space.l : maximumWidth)

    // `dialogs` says when a question is open, and the popup follows it. The popup can also close by itself (Esc, a
    // click outside): that rejects the question. A `visible` binding would break at the first such close.
    Connections {
        target: dialog.dialogs
        function onChanged() {
            if (dialog.dialogs.isOpen && !dialog.opened) dialog.open()
            else if (!dialog.dialogs.isOpen && dialog.visible) dialog.close()
        }
    }
    Component.onCompleted: if (dialogs.isOpen) open()
    onClosed: if (dialogs.isOpen) dialogs.reject()
    // the button that accepts has the focus: a key press answers
    onOpened: {
        for (let i = 0; i < buttons.count; ++i) {
            if (buttons.itemAt(i).highlighted) buttons.itemAt(i).forceActiveFocus()
        }
    }

    ColumnLayout {
        width: dialog.availableWidth
        spacing: Theme.space.m
        Label {
            objectName: "dialog_title"
            text: dialog.dialogs.title
            font.bold: true
            font.pointSize: Theme.fontSize.section
            Layout.fillWidth: true
        }
        Label {
            objectName: "dialog_text"
            text: dialog.dialogs.text
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        RowLayout {
            spacing: Theme.space.s
            Item { Layout.fillWidth: true }
            Repeater {
                id: buttons
                model: dialog.dialogs.buttons
                Button {
                    required property var modelData
                    objectName: "dialog_" + modelData.id
                    text: modelData.text
                    highlighted: modelData.role === "accept"
                    onClicked: dialog.dialogs.answer(modelData.id)
                }
            }
        }
    }
}
