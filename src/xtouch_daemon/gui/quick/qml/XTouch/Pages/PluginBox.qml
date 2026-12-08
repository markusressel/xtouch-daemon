// The plugin of a voice chat client: whether it is connected to the daemon, the steps to set it up, and a button that
// installs, updates or reinstalls it (built first where needed, which takes a few seconds), with a banner of how that
// went. A client that is not installed gets a line.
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
            icon.source: "image://icon/" + card.view.installIcon
            text: card.view.installLabel
            highlighted: card.view.installUrgent
            flat: card.view.installQuiet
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
        text: Theme.rich(card.view.steps)
    }

    // the install: under way, done (what is left to do in the client), or what went wrong
    Reveal {
        width: parent.width
        shown: card.view.outcomeShown
        Banner {
            objectName: "plugin_result_" + card.box.name.toLowerCase()
            width: parent.width
            tone: card.view.outcome.tone
            text: card.view.outcome.text
        }
    }
}
