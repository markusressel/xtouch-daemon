// The details of a row, under it when it is open: the volume in decibels, the format of its audio, where it plays to
// (in a narrow window), its channels (locked: the balance; unlocked: a volume bar per channel), the boost of a device,
// even loudness with its profile, the port and the profile of the card. Each where the row has it.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

GridLayout {
    id: details
    required property var row
    required property string key
    required property QtObject mixer
    property bool withRoute: false
    // the color of the row, for the bars of its channels
    property color hue: Theme.colors.accent
    property color edge: "transparent"

    objectName: "details_" + key
    columns: 2
    columnSpacing: Theme.space.m
    // each line as tall as a control, so lines of text and lines with a control keep the same rhythm; a little room
    // between them, so framed controls on lines next to each other don't touch
    rowSpacing: Theme.space.xs

    component Name: Label {
        color: Theme.colors.text_muted
        Layout.preferredWidth: Theme.size.mixerDetailsLabel
        Layout.minimumHeight: Theme.controlHeight
        verticalAlignment: Text.AlignVCenter
    }

    Name { text: "Volume" }
    Label {
        objectName: "decibels"
        text: details.row.hasVolume ? details.mixer.volumeText(details.row.volume) : details.row.note
        Layout.fillWidth: true
    }

    Name { text: "Format"; visible: details.row.formatText !== "" }
    Label {
        objectName: "format"
        visible: details.row.formatText !== ""
        text: details.row.formatText
        Layout.fillWidth: true
        HoverHandler { id: formatHover }
        ToolTip.visible: formatHover.hovered
        ToolTip.text: details.row.formatTip
        ToolTip.delay: Theme.tipDelay
    }

    Name { text: details.row.routeControl === "choose" ? "Choice" : details.row.isInput ? "Records" : "Plays to"; visible: details.withRoute && details.row.routeControl !== "" }
    RouteBox {
        visible: details.withRoute && details.row.routeControl !== ""
        row: details.row
        Layout.fillWidth: true
        Layout.maximumWidth: Theme.size.mixerDetailsField
        onPicked: index => details.mixer.pickRoute(details.key, index)
    }

    Name { text: "Channels"; visible: details.row.hasChannels }
    RowLayout {
        visible: details.row.hasChannels
        spacing: Theme.space.xs
        IconButton {
            objectName: "channels_lock"
            iconName: details.row.unlocked ? "lock-open-variant-outline" : "lock-outline"
            checkable: true
            checked: details.row.unlocked
            tip: details.row.unlocked ? "Lock the channels: one volume, and the balance" : "Unlock the channels: a volume bar for each"
            onClicked: details.mixer.toggleChannels(details.key)
        }
        Label {
            text: details.row.channelsText
            color: Theme.colors.text_muted
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
    }

    // unlocked: a bar per channel, named by its place (front left, ...), with its volume in percent; over both columns,
    // its names as wide as those of the details
    ColumnLayout {
        visible: details.row.hasChannels && details.row.unlocked
        Layout.columnSpan: 2
        Layout.fillWidth: true
        spacing: details.rowSpacing
        Repeater {
            model: details.row.hasChannels && details.row.unlocked ? details.row.channelBars : []
            RowLayout {
                required property var modelData
                required property int index
                Layout.fillWidth: true
                spacing: details.columnSpacing
                Name { text: modelData.name }
                VolumeBar {
                    id: channelBar
                    objectName: "channel_" + index
                    scale: details.mixer.scaleFor(details.row.minVolume, details.row.maxVolume, details.row.scaleEnd)
                    value: modelData.volume
                    hue: details.hue
                    muted: details.row.muted
                    edge: details.edge
                    Layout.fillWidth: true
                    Layout.maximumWidth: Theme.size.mixerDetailsField
                    onMoved: percent => details.mixer.setChannelVolume(details.key, index, percent)
                }
                Label {
                    text: Math.round(channelBar.shown) + " %"
                    horizontalAlignment: Text.AlignRight
                    Layout.preferredWidth: Theme.size.mixerPercentWidth
                }
                Item { Layout.fillWidth: true }
            }
        }
    }

    Name { text: "Balance"; visible: details.row.hasBalance && !details.row.unlocked }
    VolumeBar {
        objectName: "balance"
        visible: details.row.hasBalance && !details.row.unlocked
        scale: details.mixer.balanceScale
        value: Math.round(details.row.balance * 100)
        Layout.fillWidth: true
        Layout.maximumWidth: Theme.size.mixerDetailsField
        onMoved: percent => details.mixer.setBalance(details.key, percent / 100)
    }

    Name { text: "Boost"; visible: details.row.hasBoost }
    RowLayout {
        visible: details.row.hasBoost
        spacing: Theme.space.s
        SpinBox {
            objectName: "boost"
            from: 0
            to: 20
            value: details.row.boost
            ToolTip.visible: hovered
            ToolTip.text: details.row.boostTip
            ToolTip.delay: Theme.tipDelay
            onValueModified: details.mixer.setBoost(details.key, value)
        }
        Label { text: "dB" }
        Label {
            objectName: "boost_note"
            visible: details.row.boostNote !== ""
            text: details.row.boostNote
            color: Theme.colors.text_muted
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
    }

    Name { text: "Even loudness"; visible: details.row.hasLoudness }
    RowLayout {
        visible: details.row.hasLoudness
        spacing: Theme.space.s
        Switch {
            objectName: "loudness"
            checked: details.row.loudness
            onToggled: details.mixer.toggleLoudness(details.key)
            ToolTip.visible: hovered
            ToolTip.text: "Each sound as loud as the next, through a filter of the daemon"
        }
        ComboBox {
            objectName: "loudness_profile"
            enabled: details.row.loudness
            model: details.row.loudnessProfiles
            currentIndex: details.row.loudnessProfiles.indexOf(details.row.loudnessProfile)
            onActivated: index => details.mixer.pickIndex(details.key, "loudness_profile", index)
        }
    }

    Name { text: "Port"; visible: details.row.ports.length > 0 }
    ComboBox {
        objectName: "port"
        visible: details.row.ports.length > 0
        model: details.row.ports
        textRole: "text"
        currentIndex: details.row.port
        Layout.fillWidth: true
        Layout.maximumWidth: Theme.size.mixerDetailsField
        onActivated: index => details.mixer.pickIndex(details.key, "port", index)
    }

    Name { text: "Card profile"; visible: details.row.profiles.length > 0 }
    ComboBox {
        objectName: "profile"
        visible: details.row.profiles.length > 0
        model: details.row.profiles
        textRole: "text"
        currentIndex: details.row.profile
        Layout.fillWidth: true
        Layout.maximumWidth: Theme.size.mixerDetailsField
        onActivated: index => details.mixer.pickIndex(details.key, "profile", index)
    }

    // the room under the last line: a line of its own, as a layout spreads a height of its own over all its lines;
    // with the spacing above it as much as between two lines
    Item {
        Layout.columnSpan: 2
        Layout.preferredHeight: 0
    }
}
