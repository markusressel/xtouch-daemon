// The strips of the mixer as rows, one under the other, the sections under their headings; it scrolls up and down with
// the wheel. It builds only the strips in view, and tells the backend which ones those are, so only they are metered.
// Strips come and go one by one.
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

    objectName: "bank"
    spacing: Theme.space.s
    topMargin: Theme.space.xs
    bottomMargin: Theme.space.s
    clip: true
    // the strips in view are the ones built: they are the ones metered
    cacheBuffer: 0
    boundsBehavior: Flickable.StopAtBounds
    model: mixer.strips

    add: FadeInTransition {}
    remove: FadeOutTransition {}
    displaced: SlideTransition { axes: "y" }

    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    // brings the strip of `key` into view
    function show(key) {
        const at = mixer.stripIndex(key)
        if (at >= 0)
            positionViewAtIndex(at, ListView.Contain)
    }

    delegate: Loader {
        id: holder
        required property string key
        required property var row
        x: Theme.space.s
        width: ListView.view.width - 2 * Theme.space.s
        sourceComponent: row.header ? divider : strip
        Component.onCompleted: bank.mixer.showing(key, true)
        Component.onDestruction: bank.mixer.showing(key, false)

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
