// The pill of the sound server in the footer: its text and, after it, an icon with a count for what was read
// (outputs, inputs, applications). `audio` is the complete map of `Shell.bar.audio`; a click opens `details`.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Pill {
    id: pill
    required property var audio
    required property QtObject details
    // the widest it gets, as a share of the window (but not under `leastWidth`); the text is cut first
    property real maximumShare: 0.3
    property real leastWidth: 160

    objectName: "audio_pill"
    clickable: true
    tone: audio.tone
    text: audio.text
    property string tip: audio.tip
    Accessible.name: audio.name
    Layout.maximumWidth: Math.max(leastWidth, (parent ? parent.width : 0) * maximumShare)
    onClicked: popover.toggle()

    contentItem: Row {
        spacing: Theme.space.s
        FadeText {
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, pill.Layout.maximumWidth - 2 * Theme.space.s - parts.width)
            text: pill.text
            color: pill.hue
            bold: true
            elide: Text.ElideRight
        }
        Row {
            id: parts
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.space.s
            Repeater {
                model: pill.audio.parts
                Row {
                    required property var modelData
                    spacing: 2
                    Icon {
                        name: modelData.icon
                        size: Theme.iconSize.small
                        color: pill.hue
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Label {
                        text: modelData.count
                        color: pill.hue
                        font.pointSize: Theme.fontSize.caption
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }

    DetailsPopover { id: popover; anchor: pill; details: pill.details; objectName: "audio_details" }
}
