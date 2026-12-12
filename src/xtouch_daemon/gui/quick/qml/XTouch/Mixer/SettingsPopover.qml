// The settings of the mixer and its keys: the switch for volumes above 100 %, and the list of keys (F1 opens it). The
// keys come from the backend's table, the same that binds them (`mixer.keyGroups`, `mixer.shortcuts`).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Popover {
    id: settings
    required property QtObject mixer
    title: "Settings"
    preferredWidth: Theme.size.dialogWidth

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.space.m
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.space.xxs
            Label { text: "Volume above 100 %" }
            HelpText {
                text: settings.mixer.aboveUnityHelp
                Layout.fillWidth: true
            }
        }
        Switch {
            objectName: "above_unity"
            checked: settings.mixer.aboveUnity
            onToggled: settings.mixer.setAboveUnity(checked)
        }
    }

    Divider { Layout.fillWidth: true }

    Repeater {
        model: settings.mixer.keyGroups
        ColumnLayout {
            required property var modelData
            Layout.fillWidth: true
            spacing: Theme.space.xxs
            Label {
                text: modelData.title
                font.bold: true
            }
            Repeater {
                model: modelData.keys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.space.m
                    Label {
                        objectName: "key"
                        text: modelData.shown
                        font.family: "monospace"
                        Layout.preferredWidth: Theme.size.mixerDetailsLabel * 2
                    }
                    Label {
                        text: modelData.text
                        color: Theme.colors.text_muted
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
