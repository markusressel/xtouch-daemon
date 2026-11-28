// The place of the candidate, in the inspector: where its look comes from (the channel or the pool), a button to edit
// that, and the options of the place for this candidate only (`SlotPlaceForm`). It grows in while there is a place.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Reveal {
    id: place
    required property QtObject slots
    // the inspector's map (`slots.inspector`): `hasPlace` and `place`
    required property var info

    shown: info.hasPlace
    Column {
        width: parent.width
        spacing: Theme.space.xs
        SectionHeader {
            objectName: "place_title"
            text: place.info.place.title
            topPadding: Theme.space.m
        }
        RowLayout {
            width: parent.width
            spacing: Theme.space.s
            RichFadeText {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                markup: place.info.place.parts
            }
            Button {
                objectName: "edit_origin"
                Layout.alignment: Qt.AlignTop
                text: place.info.place.button
                icon.source: "image://icon/pencil-outline"
                onClicked: place.slots.editOrigin()
            }
        }
        SlotPlaceForm {
            width: parent.width
            slots: place.slots
            visible: place.info.place.form
        }
    }
}
