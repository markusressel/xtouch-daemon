// A Loader for something made once and kept while another one shows (a page, a form). While it shows it has the width
// (and with `fillHeight` the height) of `area`; hidden it keeps the size it had and leaves the tree of items of the
// window (Qt goes through all items of a window, hidden ones too, at every change of its size: the forms made so far
// made a resize slow). One that shows again comes back and takes the size of the area once.
//
// With `lazy` it is made when `shown` first becomes true (or at once with `prebuilt`), and kept after. Showing and
// hiding it (the opacity and `visible`) is up to the one that uses it.
import QtQuick

Loader {
    id: kept
    // the item whose size it takes while it shows: its siblings share it, so it is never the parent by default
    required property Item area
    property bool fillHeight: true
    // whether it is the one that shows now, and whether it is made only once it was
    property bool shown: true
    property bool lazy: false
    // made although it never showed (in the background)
    property bool prebuilt: false
    property bool visited: false
    // the size it had when it was hidden: it keeps it, so showing it again does not make the area re-lay it out
    property real heldWidth: 0
    property real heldHeight: 0

    active: !lazy || visited || prebuilt
    width: visible ? (area ? area.width : 0) : heldWidth
    Binding on height {
        when: kept.fillHeight
        value: kept.visible ? (kept.area ? kept.area.height : 0) : kept.heldHeight
    }

    function hold() {
        heldWidth = area ? area.width : 0
        heldHeight = area ? area.height : 0
    }
    // out of the window while hidden, back in before it shows
    function park() {
        if (item)
            item.parent = visible ? kept : null
    }
    onShownChanged: if (shown) visited = true
    onVisibleChanged: {
        if (!visible) hold()
        park()
    }
    onLoaded: park()
    Component.onCompleted: {
        if (shown) visited = true
        hold()
    }
}
