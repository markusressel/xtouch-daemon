// The plugin of a voice chat client: whether it is connected to the daemon, the steps to set it up, and a button that
// installs it (it is built first where needed, which takes a few seconds). A client that is not installed gets a line.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
import XTouch.Forms

Card {
    id: card
    required property QtObject box
    readonly property var view: box.view
    objectName: "plugin_" + box.name.toLowerCase()

    StatusHeader {
        width: parent.width
        name: card.view.name
        pillName: "plugin_pill_" + card.box.name.toLowerCase()
        status: card.view.pill
        Button {
            objectName: "install_" + card.box.name.toLowerCase()
            visible: !card.view.compact
            icon.source: "image://icon/download"
            text: "Install " + card.view.name + " plugin"
            enabled: card.view.installEnabled
            ToolTip.visible: hovered
            ToolTip.text: card.view.installTip
            onClicked: card.box.install()
        }
    }

    Reveal {
        width: parent.width
        shown: card.view.detail !== ""
        HelpLabel { width: parent.width; text: card.view.detail }
    }

    HelpLabel {
        objectName: "plugin_steps_" + card.box.name.toLowerCase()
        width: parent.width
        textFormat: Text.RichText
        text: card.view.steps
    }

    Reveal {
        width: parent.width
        shown: card.view.outcome !== null
        TextEdit {
            objectName: "plugin_result_" + card.box.name.toLowerCase()
            width: parent.width
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.Wrap
            text: card.view.outcome ? card.view.outcome.text : ""
            color: card.view.outcome ? Theme.colors[card.view.outcome.color] : Theme.colors.text
            font: Qt.application.font
        }
    }
}
