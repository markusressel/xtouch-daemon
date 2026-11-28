// The scrolling page of a settings entry: its content goes into a column that is as wide as the window allows, up to
// `maxWidth`, with room around it. `reveal(item, margin)` (of `SmoothScroll`) scrolls an item of it into view.
import QtQuick
import XTouch
import XTouch.Controls

SmoothScroll {
    id: scroll
    // the widest the column gets: lines of options stay readable
    property real maxWidth: 900
    property alias spacing: body.spacing
    default property alias content: body.data

    contentHeight: body.height + 2 * Theme.space.xl

    Column {
        id: body
        x: Theme.space.xl
        y: Theme.space.xl
        width: Math.min(scroll.width - 2 * Theme.space.xl, scroll.maxWidth)
        spacing: Theme.space.l
    }
}
