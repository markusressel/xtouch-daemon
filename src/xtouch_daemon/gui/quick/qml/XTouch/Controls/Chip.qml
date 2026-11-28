// A thing of the configuration in its color (`entity`: `state`, `channel`, `presence`, `slot`; it names a color of
// `Theme.colors`, so it is `entity` and not `kind`: the pages set it by that name): outlined for a part of a
// condition, filled (a tint, text in `text`) for what is shown. `swatches`: colors of LCDs before the text.
import QtQuick
import XTouch

Rectangle {
    id: chip
    property string text
    property string entity: "channel"
    property color hue: Theme.colors[entity] !== undefined ? Theme.colors[entity] : Theme.colors.channel
    property bool filled: false
    property var swatches: []
    // a chip given less room than its text cuts the text at the end
    property alias elide: label.elide
    property real maximumWidth: Infinity
    // the room of the swatches before the text
    readonly property real swatchRoom: swatches.length * (Theme.dot.medium + Theme.space.xs)

    radius: Theme.radius.pill
    color: filled ? Theme.tint(hue, Theme.wash.hover) : "transparent"
    border.color: hue
    border.width: 1
    implicitHeight: label.implicitHeight + 2 * Theme.space.xxs
    // whole pixels: a layout rounds the width it gives down, and a text a fraction of a pixel short of its width is cut
    implicitWidth: Math.min(maximumWidth, Math.ceil(swatchRoom + label.implicitWidth + 2 * Theme.space.s))
    Behavior on color { ColorFade {} }
    Behavior on border.color { ColorFade {} }

    Row {
        id: content
        anchors.verticalCenter: parent.verticalCenter
        x: Theme.space.s
        spacing: Theme.space.xs
        Repeater {
            model: chip.swatches
            Swatch {
                required property var modelData
                anchors.verticalCenter: parent.verticalCenter
                color: modelData
            }
        }
        FadeText {
            id: label
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max(0, Math.min(implicitWidth, chip.width - 2 * Theme.space.s - chip.swatchRoom))
            elide: Text.ElideRight
            text: chip.text
            color: chip.filled ? Theme.colors.text : chip.hue
        }
    }
}
