// A Loader for something made once and kept while another one shows (a page, a form). While it shows it has the width
// (and with `fillHeight` the height) of `area`; hidden it keeps the size it had and leaves the tree of items of the
// window (Qt goes through all items of a window, hidden ones too, at every change of its size: the forms made so far
// made a resize slow). One that shows again comes back and takes the size of the area once.
//
// With `lazy` it is made when `shown` first becomes true, and kept after. Showing and hiding it (the opacity and
// `visible`) is up to the one that uses it.
//
// It is built over several frames (`asynchronous`), so the window keeps drawing and takes input while a big page
// builds. Whoever needs the item waits for `loaded` (or `ready`), never for a time. While it builds, the `placeholder`
// shows (a `Skeleton`): only when the build takes longer than `Theme.placeholderDelay`, so a fast build shows no
// placeholder; the placeholder then fades out and the content fades in.
import QtQuick
import XTouch

Loader {
    id: kept
    // the item whose size it takes while it shows: its siblings share it, so it is never the parent by default
    required property Item area
    property bool fillHeight: true
    // whether it is the one that shows now, and whether it is made only once it was
    property bool shown: true
    property bool lazy: false
    property bool visited: false
    // what shows while the content builds; none: nothing
    property Component placeholder: null
    // the content is made and in place
    readonly property bool ready: status === Loader.Ready
    // the height of what shows now: the content, or the placeholder while there is none
    readonly property real contentHeight: item ? item.height : veilContent.item ? veilContent.item.height : 0
    // the size it had when it was hidden: it keeps it, so showing it again does not make the area re-lay it out
    property real heldWidth: 0
    property real heldHeight: 0
    // the build took longer than `Theme.placeholderDelay`: the placeholder shows, and the content fades in after it
    property bool slow: false
    // how much of the content shows: it fades in after a placeholder, and shows at once without one
    property real built: ready ? 1 : 0

    active: !lazy || visited
    asynchronous: true
    width: visible ? (area ? area.width : 0) : heldWidth
    Binding on height {
        when: kept.fillHeight
        value: kept.visible ? (kept.area ? kept.area.height : 0) : kept.heldHeight
    }
    Behavior on built { enabled: kept.slow; NumberAnimation { duration: Theme.fade; easing.type: Easing.InOutQuad } }
    Binding {
        target: kept.item
        property: "opacity"
        value: kept.built
        when: kept.item !== null
        restoreMode: Binding.RestoreNone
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
    onStatusChanged: if (status === Loader.Loading) slow = false
    Component.onCompleted: {
        if (shown) visited = true
        hold()
    }

    // The one timer here is a display rule, not a wait for work: a build that is done within the delay shows no
    // placeholder at all (it would only flash), so the placeholder shows only for a build that is still going on.
    Timer {
        interval: Theme.placeholderDelay
        running: kept.status === Loader.Loading && kept.placeholder !== null
        onTriggered: kept.slow = true
    }

    // the placeholder: it fades in while the build goes on, and out when the content is there
    Item {
        id: veil
        objectName: "placeholder"
        readonly property bool wanted: kept.slow && kept.status === Loader.Loading
        width: kept.width
        height: veilContent.item ? veilContent.item.height : 0
        z: 1
        opacity: wanted ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.fade; easing.type: Easing.InOutQuad } }
        Loader {
            id: veilContent
            width: parent.width
            active: veil.wanted || veil.opacity > 0
            sourceComponent: kept.placeholder
        }
    }
}
