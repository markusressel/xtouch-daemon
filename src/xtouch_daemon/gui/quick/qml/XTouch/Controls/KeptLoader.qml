// A Loader for something made once and kept while another one shows (a page, a form). While it shows it has the width
// (and with `fillHeight` the height) of `area`; hidden it keeps the size it had and leaves the tree of items of the
// window (Qt goes through all items of a window, hidden ones too, at every change of its size: the forms made so far
// made a resize slow). One that shows again comes back and takes the size of the area once.
import QtQuick

Loader {
    id: kept
    property Item area: parent
    property bool fillHeight: true
    property real heldWidth: 0
    property real heldHeight: 0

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
    onVisibleChanged: {
        if (!visible) hold()
        park()
    }
    onLoaded: park()
    Component.onCompleted: hold()
}
