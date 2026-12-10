// The icon and the short word of what holds a slot (`icon` as `image://icon/<name>`, `text`), muted: "plays", "window".
import QtQuick
import XTouch
import XTouch.Controls

Row {
    id: chip
    property string icon: ""
    property string text: ""

    spacing: Theme.space.xs
    Icon {
        name: chip.icon
        size: Theme.iconSize.small
        color: Theme.colors.text_muted
        anchors.verticalCenter: parent.verticalCenter
    }
    FadeText {
        text: chip.text
        color: Theme.colors.text_muted
        font.pointSize: Theme.fontSize.caption
        anchors.verticalCenter: parent.verticalCenter
    }
}
