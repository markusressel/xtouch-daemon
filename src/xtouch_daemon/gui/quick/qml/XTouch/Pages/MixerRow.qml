// A row of the mixer: an application that plays or records, an output, an input or a sound card. Its icon, name and
// what it plays; the default (a star) and Mute; the volume; and under them where it plays to, the port, the profile of
// its card and the balance, as far as it has them. The row (`row`) is complete; the page (`mixer`) does the changes.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Rectangle {
    id: mixerRow
    required property string key
    required property var row
    required property QtObject mixer
    readonly property bool hasChoices: row.targets.length > 0 || row.ports.length > 0 || row.profiles.length > 0

    objectName: "mixer_row_" + key
    implicitHeight: column.implicitHeight + 2 * Theme.space.s
    radius: Theme.radius.large
    color: Theme.colors.raised
    border.width: row.isDefault ? Theme.focusWidth : 1
    border.color: row.isDefault ? Theme.colors.accent : Theme.colors.border
    Behavior on border.color { ColorFade {} }

    Column {
        id: column
        x: Theme.space.m
        y: Theme.space.s
        width: mixerRow.width - 2 * Theme.space.m
        spacing: Theme.space.xs

        RowLayout {
            width: parent.width
            spacing: Theme.space.s

            Icon {
                name: mixerRow.row.icon
                color: mixerRow.row.dim ? Theme.colors.text_muted : Theme.colors.text
            }
            Label {
                text: mixerRow.row.title
                font.bold: true
                elide: Text.ElideRight
                color: mixerRow.row.dim ? Theme.colors.text_muted : Theme.colors.text
                // the name keeps its width; what it plays gives way
                Layout.preferredWidth: implicitWidth
                Layout.minimumWidth: Math.min(implicitWidth, Theme.size.mixerChoiceWidth / 2)
                Layout.fillWidth: false
            }
            Label {
                text: mixerRow.row.detail
                color: Theme.colors.text_muted
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            IconButton {
                objectName: "default"
                visible: mixerRow.row.canDefault
                iconName: mixerRow.row.isDefault ? "star" : "star-outline"
                iconColor: mixerRow.row.isDefault ? Theme.colors.accent : null
                tip: mixerRow.row.isDefault ? "The default" : "Make it the default"
                onClicked: if (!mixerRow.row.isDefault) mixerRow.mixer.makeDefault(mixerRow.key)
            }
            IconButton {
                objectName: "mute"
                visible: mixerRow.row.hasVolume
                iconName: mixerRow.row.muted ? "volume-off" : "volume-high"
                iconColor: mixerRow.row.muted ? Theme.colors.error : null
                tip: mixerRow.row.muted ? "Muted: click to unmute" : "Mute"
                onClicked: mixerRow.mixer.toggleMute(mixerRow.key)
            }
        }

        RowLayout {
            visible: mixerRow.row.hasVolume
            width: parent.width
            spacing: Theme.space.s

            Slider {
                id: volume
                objectName: "volume"
                from: 0
                to: mixerRow.mixer.maxVolume
                stepSize: 1
                opacity: mixerRow.row.muted ? Theme.disabledOpacity : 1
                Layout.fillWidth: true
                onMoved: mixerRow.mixer.setVolume(mixerRow.key, Math.round(value))
                Behavior on value { NumberAnimation { duration: Theme.fade; easing.type: Easing.OutCubic } }

                // the sound server's value, except while the hand is on the slider
                Binding {
                    target: volume
                    property: "value"
                    value: mixerRow.row.volume
                    when: !volume.pressed
                    restoreMode: Binding.RestoreNone
                }
                // 100 %: above it the sound server amplifies
                Rectangle {
                    x: volume.leftPadding + (volume.availableWidth - Theme.size.sliderHandle) * 100 / volume.to
                       + Theme.size.sliderHandle / 2
                    y: volume.topPadding + volume.availableHeight / 2 + Theme.size.sliderTrack
                    width: 1
                    height: Theme.size.sliderTrack * 2
                    color: Theme.colors.text_muted
                }
            }
            Label {
                text: Math.round(volume.value) + " %"
                horizontalAlignment: Text.AlignRight
                color: mixerRow.row.muted ? Theme.colors.text_muted : Theme.colors.text
                Layout.preferredWidth: Theme.size.mixerPercentWidth
            }
        }

        Flow {
            visible: mixerRow.hasChoices || mixerRow.row.hasBalance
            width: parent.width
            spacing: Theme.space.s

            ComboBox {
                objectName: "target"
                visible: mixerRow.row.targets.length > 0
                width: Theme.size.mixerChoiceWidth
                model: mixerRow.row.targets
                textRole: "text"
                currentIndex: mixerRow.row.target
                displayText: currentIndex < 0 ? "Elsewhere" : currentText
                ToolTip.visible: hovered && !popup.visible
                ToolTip.text: mixerRow.row.targetTip
                onActivated: index => mixerRow.mixer.pick(mixerRow.key, "target", mixerRow.row.targets[index].value)
            }
            ComboBox {
                objectName: "port"
                visible: mixerRow.row.ports.length > 0
                width: Theme.size.mixerChoiceWidth
                model: mixerRow.row.ports
                textRole: "text"
                currentIndex: mixerRow.row.port
                ToolTip.visible: hovered && !popup.visible
                ToolTip.text: "The port: where the sound goes on the card"
                onActivated: index => mixerRow.mixer.pick(mixerRow.key, "port", mixerRow.row.ports[index].value)
            }
            ComboBox {
                objectName: "profile"
                visible: mixerRow.row.profiles.length > 0
                width: Theme.size.mixerChoiceWidth
                model: mixerRow.row.profiles
                textRole: "text"
                currentIndex: mixerRow.row.profile
                ToolTip.visible: hovered && !popup.visible
                ToolTip.text: "The profile of the sound card: which outputs and inputs it has"
                onActivated: index => mixerRow.mixer.pick(mixerRow.key, "profile", mixerRow.row.profiles[index].value)
            }
            Row {
                visible: mixerRow.row.hasBalance
                height: Theme.controlHeight
                spacing: Theme.space.xs
                Label { text: "L"; color: Theme.colors.text_muted; anchors.verticalCenter: parent.verticalCenter }
                Slider {
                    id: balance
                    objectName: "balance"
                    from: -1
                    to: 1
                    width: Theme.size.mixerBalanceWidth
                    anchors.verticalCenter: parent.verticalCenter
                    ToolTip.visible: hovered
                    ToolTip.text: "Balance: double-click to center"
                    onMoved: mixerRow.mixer.setBalance(mixerRow.key, value)
                    Binding {
                        target: balance
                        property: "value"
                        value: mixerRow.row.balance
                        when: !balance.pressed
                        restoreMode: Binding.RestoreNone
                    }
                    TapHandler {
                        acceptedButtons: Qt.LeftButton
                        onDoubleTapped: mixerRow.mixer.setBalance(mixerRow.key, 0)
                    }
                }
                Label { text: "R"; color: Theme.colors.text_muted; anchors.verticalCenter: parent.verticalCenter }
            }
        }
    }
}
