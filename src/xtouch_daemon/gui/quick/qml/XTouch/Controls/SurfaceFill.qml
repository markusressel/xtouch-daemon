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

    // the layers lie on `base`: alone (nearly see-through), the fade from an opaque `base` to them would pass a
    // half-opaque gray, a flash, and end on what is behind the control instead of on the control
    color: !tinted ? base
        : down ? layered(Theme.layer.press)
        : selected ? Theme.colors.accent_tint
        : hovered ? layered(Theme.layer.hover) : base
    // the layer on `base`; on a transparent `base` the layer alone: `Qt.tint` would lay it on the black of
    // "transparent" and make what is behind darker, not lighter
    function layered(alpha: real): color {
        const layer = Theme.tint(Theme.colors.text, alpha)
        return base.a === 0 ? layer : Qt.tint(base, layer)
    }
    Behavior on color { ColorFade {} }
}
