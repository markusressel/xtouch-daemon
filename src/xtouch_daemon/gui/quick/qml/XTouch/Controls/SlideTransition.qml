// The transition of what moves aside for a row that comes or goes: it glides along `axes` (`y`, or `x,y` in a flow).
// Use it as the `displaced` or `move` of a list. A row whose `add` transition (a fade, a growth) it cuts short ends at
// full opacity and size: without that it would stay half faded, an empty gap in the list (Qt leaves an interrupted
// transition where it was).
import QtQuick
import XTouch

Transition {
    property string axes: "y"

    ResizeAnimation { properties: axes }
    NumberFade { property: "opacity"; to: 1 }
    ResizeAnimation { property: "scale"; to: 1 }
}
