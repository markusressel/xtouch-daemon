// A tooltip: inside the window, on a raised card, after a short rest of the mouse; it fades in.
import QtQuick
import QtQuick.Templates as T
import XTouch
import XTouch.Controls

T.ToolTip {
    id: control
    popupType: T.Popup.Item
    x: parent ? (parent.width - implicitWidth) / 2 : 0
    y: parent ? parent.height + Theme.space.xs : 0
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset,
                            implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
                             implicitContentHeight + topPadding + bottomPadding)
    margins: Theme.space.s
    padding: Theme.space.s
    delay: Theme.tipDelay
    closePolicy: T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutsideParent | T.Popup.CloseOnReleaseOutsideParent

    enter: FadeInTransition {}
    exit: FadeOutTransition {}

    contentItem: Text {
        // StyledText joins lines: a line break of the tip is a <br>
        text: control.text.replace(/\n/g, "<br>")
        font: control.font
        wrapMode: Text.Wrap
        textFormat: Text.StyledText
        color: Theme.colors.text
        linkColor: Theme.colors.accent
    }

    background: PopupBackground {
        radius: Theme.radius.medium
    }
}
