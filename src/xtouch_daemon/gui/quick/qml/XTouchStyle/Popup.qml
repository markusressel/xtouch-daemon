// A popup inside the window (never a window of its own: it would grab the keyboard and the mouse): a raised card
// that fades and grows in.
import QtQuick
import QtQuick.Templates as T
import XTouch
import XTouch.Controls

T.Popup {
    id: control
    popupType: T.Popup.Item
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset,
                            contentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
                             contentHeight + topPadding + bottomPadding)
    padding: Theme.space.m

    enter: GrowTransition { fromScale: 0.95 }
    exit: FadeOutTransition {}

    background: Rectangle {
        color: Theme.colors.raised
        border.color: Theme.colors.border
        radius: Theme.radius.large
    }

    T.Overlay.modal: Rectangle { color: Theme.colors.scrim }
    T.Overlay.modeless: Rectangle { color: "transparent" }
}
