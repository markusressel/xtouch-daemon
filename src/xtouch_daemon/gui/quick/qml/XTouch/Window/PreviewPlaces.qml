// The control Preview of the footer: where the changes show before they are saved, a button per place (`places` of
// `Shell.bar`: `id`, `text`, `checked`, `enabled`, `tip`). It shows only while there is something to preview.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Row {
    id: preview
    required property var places
    property bool shown: true
    signal picked(string id)

    objectName: "preview"
    visible: opacity > 0
    opacity: shown ? 1 : 0
    Behavior on opacity { NumberFade {} }
    spacing: 0

    Label {
        text: "Preview"
        color: Theme.colors.text_muted
        font.pointSize: Theme.fontSize.caption
        anchors.verticalCenter: parent.verticalCenter
        rightPadding: Theme.space.s
    }
    Repeater {
        model: preview.places
        delegate: Button {
            required property var modelData
            objectName: "place_" + modelData.id
            text: modelData.text
            checkable: true
            checked: modelData.checked
            enabled: modelData.enabled
            // a key typed into the window must not press it: Enter in a field would send the changes to the device
            focusPolicy: Qt.NoFocus
            property string tip: modelData.tip
            Accessible.name: "Preview: " + modelData.text
            onClicked: preview.picked(modelData.id)
        }
    }
}
