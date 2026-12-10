// A button with only an icon (`iconName`, an mdi icon); `tip` says what it does, as a tooltip and to screen readers.
import QtQuick
import QtQuick.Controls

ToolButton {
    id: button
    property string iconName
    property string tip
    // the color of the icon; null keeps the one of the style (the text color, the accent while checked)
    property var iconColor: null
    // the radius of its shape under the mouse, -1 for the style's: for a button inside a chip, whose corners it follows
    property real corner: -1
    icon.source: iconName !== "" ? "image://icon/" + iconName : ""
    icon.color: iconColor !== null ? iconColor : undefined
    display: AbstractButton.IconOnly
    text: tip
    Accessible.name: tip
    ToolTip.visible: hovered && tip !== ""
    ToolTip.text: tip
    Binding {
        when: button.corner >= 0
        target: button.background
        property: "radius"
        value: button.corner
    }
}
