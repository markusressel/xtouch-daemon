// The control Preview of the footer: where the changes show before they are saved, one of a row of buttons (the items
// of `Segmented` from `places` of `Shell.bar`). It shows only while there is something to preview.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Row {
    id: preview
    required property var places
    property bool shown: true
    signal picked(string value)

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
    Segmented {
        objectName: "place"
        items: preview.places
        // a key typed into the window must not press it: Enter in a field would send the changes to the device
        takesFocus: false
        onPicked: value => preview.picked(value)
    }
}
