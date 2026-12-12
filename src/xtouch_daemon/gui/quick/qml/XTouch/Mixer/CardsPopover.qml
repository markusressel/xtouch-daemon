// The sound cards and their profiles: which outputs and inputs each card has (e.g. Analog Stereo Duplex, HDMI, a
// Bluetooth codec). Also the cards whose outputs aren't there in the profile they are in now.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Popover {
    id: cards
    required property QtObject mixer
    title: "Sound cards"
    preferredWidth: Theme.size.dialogWidth

    Label {
        visible: cards.mixer.cards.count === 0
        text: "The sound server has no sound card."
        color: Theme.colors.text_muted
    }
    Repeater {
        model: cards.mixer.cards
        ColumnLayout {
            required property string key
            required property var row
            objectName: "card_" + key
            Layout.fillWidth: true
            spacing: Theme.space.xxs
            Label {
                text: row.title
                font.bold: true
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            Label {
                text: row.detail
                color: Theme.colors.text_muted
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            ComboBox {
                objectName: "profile"
                Layout.fillWidth: true
                model: row.profiles
                textRole: "text"
                currentIndex: row.profile
                onActivated: index => cards.mixer.pick(key, "profile", row.profiles[index].value)
            }
        }
    }
}
