// A button that removes something: "Remove" with a trash icon, both in the error color while it can be pressed. Its
// tooltip says what goes (`tip`).
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import XTouch

Button {
    id: remove
    property string tip: ""
    readonly property color danger: enabled ? Theme.colors.error : Theme.colors.text_muted

    text: "Remove"
    icon.source: "image://icon/delete-outline"
    ToolTip.visible: hovered && tip !== ""
    ToolTip.text: tip
    contentItem: IconLabel {
        spacing: remove.spacing
        display: remove.display
        icon: remove.icon
        text: remove.text
        font: remove.font
        color: remove.danger
        defaultIconColor: remove.danger
    }
}
