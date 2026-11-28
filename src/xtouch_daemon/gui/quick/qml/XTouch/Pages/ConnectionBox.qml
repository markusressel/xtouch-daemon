// How the daemon's connection (to the broker, to the API) is doing, and a button that tries the settings as they are in
// the editor, also unsaved ones, once. Only the latest result shows.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
import XTouch.Forms

Card {
    id: box
    required property QtObject section
    readonly property var view: section.live.view
    readonly property var tools: section.form.tools
    objectName: "connection_" + section.name

    StatusHeader {
        width: parent.width
        name: "The daemon"
        pillName: "live_" + box.section.name
        status: box.view.live
        Button {
            objectName: "test_" + box.section.name
            icon.source: "image://icon/lan-connect"
            text: "Test connection"
            enabled: !box.view.testing
            ToolTip.visible: hovered
            ToolTip.text: box.view.testTip
            onClicked: box.section.test()
        }
    }

    HelpLabel {
        objectName: "live_detail_" + box.section.name
        width: parent.width
        text: box.tools.help(box.view.live.tip, Theme.mode, "", "")
    }

    Reveal {
        width: parent.width
        shown: box.view.test !== null
        Column {
            width: parent.width
            spacing: Theme.space.xs
            Label {
                objectName: "test_result_" + box.section.name
                width: parent.width
                text: box.view.test ? box.view.test.text : ""
                wrapMode: Text.Wrap
                color: box.view.test ? Theme.colors[box.view.test.color] : Theme.colors.text
            }
            HelpLabel {
                visible: !!box.view.test && box.view.test.tip !== ""
                width: parent.width
                text: box.view.test ? box.tools.help(box.view.test.tip, Theme.mode, "", "") : ""
            }
        }
    }
}
