// The strips of the mixer as rows, one under the other, the sections under their headings, under the control surface as
// it shows now (while the daemon runs); it scrolls up and down with the wheel. In a wide window the rows keep a width
// that reads well, in the middle. It builds only the strips in view, and tells the backend which ones those are, so
// only they are metered. Strips come and go one by one.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

ListView {
    id: bank
    required property QtObject mixer
    property bool compact: false
    // the key of the strip the control surface's strip under the mouse shows, "" for none
    property string highlightedKey: ""
    property Item dragLayer: null
    // the column of the rows: as wide as the window lets it be, up to a width that reads well
    readonly property real column: Math.min(width - 2 * Theme.space.l, Theme.size.mixerContentMaximum)
    readonly property real columnX: (width - column) / 2


    objectName: "bank"
    spacing: Theme.space.s
    bottomMargin: Theme.space.l
    clip: true
    // the strips in view are the ones built: they are the ones metered
    cacheBuffer: 0
    boundsBehavior: Flickable.StopAtBounds
    model: mixer.strips

    add: FadeInTransition {}
    remove: FadeOutTransition {}
    displaced: SlideTransition { axes: "y" }

    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    // the control surface as it shows now, while the daemon runs
    header: Item {
        width: bank.width
        height: surface.visible ? surface.implicitHeight + Theme.space.l : Theme.space.s
        // the control surface comes and goes with the daemon: the list shows it from its start
        onHeightChanged: bank.positionViewAtBeginning()
        SurfaceBar {
            id: surface
            objectName: "surface_bar"
            visible: bank.mixer.daemonRuns && !bank.compact
            x: bank.columnX
            y: Theme.space.l
            width: bank.column
            mixer: bank.mixer
            onHovered: key => bank.highlightedKey = key
            onPicked: key => bank.show(key)
        }
    }

    // brings the strip of `key` into view
    function show(key) {
        const at = mixer.stripIndex(key)
        if (at >= 0)
            positionViewAtIndex(at, ListView.Contain)
    }

    // the list puts each row at the left: the row is in the middle inside it
    delegate: Item {
        id: holder
        required property string key
        required property var row
        width: ListView.view.width
        implicitHeight: loader.implicitHeight
        height: implicitHeight
        Component.onCompleted: bank.mixer.showing(key, true)
        Component.onDestruction: bank.mixer.showing(key, false)

        Loader {
            id: loader
            x: bank.columnX
            width: bank.column
            sourceComponent: holder.row.header ? divider : strip
        }

        Component {
            id: divider
            SectionDivider { key: holder.key; row: holder.row }
        }
        Component {
            id: strip
            MixerStrip {
                key: holder.key
                row: holder.row
                mixer: bank.mixer
                compact: bank.compact
                highlighted: bank.highlightedKey === holder.key
                dragLayer: bank.dragLayer
            }
        }
    }
}
