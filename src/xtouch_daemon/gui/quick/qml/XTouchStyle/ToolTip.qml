// A tooltip: inside the window, on a raised card, after a short rest of the mouse; it fades in.
import QtQuick
import QtQuick.Templates as T
import XTouch
import XTouch.Controls

T.ToolTip {
    id: control
    // names in the text to color as channels, e.g. the application a strip controls
    property var names: []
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
    // as small as the help under an option
    font.pointSize: Theme.fontSize.caption
    closePolicy: T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutsideParent | T.Popup.CloseOnReleaseOutsideParent

    enter: FadeInTransition {}
    exit: FadeOutTransition {}

    contentItem: Text {
        // the words of the configuration in their colors, as in the help of an option, and its line breaks
        text: Theme.tip(control.text, control.names)
        font: control.font
        wrapMode: Text.Wrap
        textFormat: Text.RichText
        color: Theme.colors.text
        linkColor: Theme.colors.accent
    }

    background: PopupBackground {
        radius: Theme.radius.medium
    }
}
