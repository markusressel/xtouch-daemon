// The fill of a control's surface, the one rule of hover and press: its `base` color, a light layer of the text
// color while the mouse is on it (`hovered`) or presses it (`down`), the tint of a selection while it is `selected`.
// `tinted: false` keeps `base` (a fill of its own, e.g. the accent of the button to press).
import QtQuick
import XTouch

Rectangle {
    property bool down: false
    property bool hovered: false
    property bool selected: false
    property bool tinted: true
    property color base: "transparent"

    color: !tinted ? base
        : down ? Theme.tint(Theme.colors.text, Theme.layer.press)
        : selected ? Theme.colors.accent_tint
        : hovered ? Theme.tint(Theme.colors.text, Theme.layer.hover) : base
    Behavior on color { ColorFade {} }
}
