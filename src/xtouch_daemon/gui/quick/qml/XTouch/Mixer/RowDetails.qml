// The details of a row, under it when it is open: the volume in decibels, where it plays to (in a narrow window), the
// balance, even loudness with its profile, the port and the profile of the card. Each where the row has it.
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

    objectName: "details_" + key
    columns: 2
    columnSpacing: Theme.space.m
    rowSpacing: Theme.space.xs
    // the room under the last line
    height: implicitHeight + Theme.space.s

    component Name: Label {
        color: Theme.colors.text_muted
        Layout.preferredWidth: Theme.size.mixerDetailsLabel
    }

    Name { text: "Volume" }
    Label {
        objectName: "decibels"
        text: details.row.hasVolume ? details.mixer.volumeText(details.row.volume) : details.row.note
        Layout.fillWidth: true
    }

    Name { text: details.row.routeControl === "choose" ? "Choice" : details.row.isInput ? "Records" : "Plays to"; visible: details.withRoute && details.row.routeControl !== "" }
    RouteBox {
        visible: details.withRoute && details.row.routeControl !== ""
        row: details.row
        Layout.fillWidth: true
        Layout.maximumWidth: Theme.size.mixerDetailsField
        onPicked: index => details.mixer.pickRoute(details.key, index)
    }

    Name { text: "Balance"; visible: details.row.hasBalance }
    VolumeBar {
        objectName: "balance"
        visible: details.row.hasBalance
        scale: details.mixer.balanceScale
        value: Math.round(details.row.balance * 100)
        Layout.fillWidth: true
        Layout.maximumWidth: Theme.size.mixerDetailsField
        onMoved: percent => details.mixer.setBalance(details.key, percent / 100)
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
}
