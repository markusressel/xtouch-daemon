// A button with only an icon (`iconName`, an mdi icon); `tip` says what it does, as a tooltip and to screen readers.
import QtQuick
import QtQuick.Controls

ToolButton {
    id: button
    property string iconName
    property string tip
    property color tint: "transparent"
    icon.source: iconName !== "" ? "image://icon/" + iconName : ""
    icon.color: tint.a > 0 ? tint : undefined
    display: AbstractButton.IconOnly
    text: tip
    Accessible.name: tip
    ToolTip.visible: hovered && tip !== ""
    ToolTip.text: tip
}
