// The question before a state switches between sources and a condition: it removes what the other way had, so it asks
// first. It opens while the backend has a question (`switchQuestion.open`), at the control that was clicked (`anchor`).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Popover {
    id: question
    required property QtObject backend
    readonly property var asked: backend.switchQuestion

    objectName: "switch_question"
    title: asked.title
    // whichever way it closes, the old choice stays unless it was confirmed
    onClosed: backend.cancelSwitch()

    Connections {
        target: question.backend
        function onQuestionChanged() {
            if (question.asked.open) question.open()
            else question.close()
        }
    }

    Label {
        objectName: "switch_text"
        Layout.fillWidth: true
        text: question.asked.text
        textFormat: Text.RichText
        wrapMode: Text.Wrap
    }
    RowLayout {
        spacing: Theme.space.s
        Button {
            objectName: "switch_confirm"
            text: question.asked.accept
            highlighted: true
            onClicked: question.backend.confirmSwitch()
        }
        Button {
            objectName: "switch_cancel"
            text: "Cancel"
            onClicked: question.close()
        }
    }
}
