import QtQuick
import QtQuick.Controls.impl
import QtQuick.Templates as T
import XTouch
import XTouch.Controls

T.TabButton {
    id: control
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset,
                            implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
                             implicitContentHeight + topPadding + bottomPadding)
    padding: Theme.space.s
    spacing: Theme.space.xs
    icon.width: Theme.iconSize.large
    icon.height: Theme.iconSize.large
    hoverEnabled: true

    contentItem: IconLabel {
        spacing: control.spacing
        mirrored: control.mirrored
        display: control.display
        icon: control.icon
        text: control.text
        font: control.font
        color: control.checked ? Theme.colors.accent : control.hovered ? Theme.colors.text : Theme.colors.text_muted
        defaultIconColor: control.checked ? Theme.colors.accent : control.hovered ? Theme.colors.text : Theme.colors.text_muted
        Behavior on color { ColorFade {} }
    }

    background: Rectangle {
        implicitHeight: Theme.controlHeight
        color: control.hovered && !control.checked ? Theme.tint(Theme.colors.text, Theme.layer.hover) : "transparent"
        Behavior on color { ColorFade {} }
    }
}
