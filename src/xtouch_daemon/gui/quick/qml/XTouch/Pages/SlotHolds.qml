// What holds what the slot shows: a line for each reason (an icon and its words), the timer that runs for it with the
// words of what it does, and what the slot shows after it (`info.holdThen`). Under the steps of why, in `SlotStatusBox`.
import QtQuick
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Reveal {
    id: holds
    required property QtObject slots
    required property var info
    objectName: "holds"
    shown: info.holdShown

    Column {
        spacing: Theme.space.xs
        FadeText {
            text: "Holds"
            color: Theme.colors.text_muted
        }
        AnimatedList {
            objectName: "hold_reasons"
            width: parent.width
            spacing: Theme.space.xxs
            model: holds.slots.holdReasons
            delegate: RowLayout {
                id: reason
                required property var row
                required property string key
                objectName: "hold_reason_" + key
                width: ListView.view.width
                spacing: Theme.space.s
                Icon {
                    name: reason.row.icon
                    size: Theme.iconSize.small
                    color: Theme.colors.text_muted
                    Layout.alignment: Qt.AlignVCenter
                }
                FadeText {
                    Layout.fillWidth: true
                    text: reason.row.text
                    elide: Text.ElideRight
                    font.pointSize: Theme.fontSize.body
                }
            }
        }
        FadeText {
            objectName: "hold_words"
            width: parent.width
            text: holds.info.holdWords
            fade: false  // a countdown, changes every second
            visible: text !== ""
            font.pointSize: Theme.fontSize.body
        }
        HoldBar {
            objectName: "hold_timer"
            width: parent.width
            timer: holds.info.holdTimer
        }
        FadeText {
            objectName: "hold_then"
            width: parent.width
            text: holds.info.holdThen
            visible: text !== ""
            color: Theme.colors.text_muted
            elide: Text.ElideRight
            font.pointSize: Theme.fontSize.body
        }
    }
}
