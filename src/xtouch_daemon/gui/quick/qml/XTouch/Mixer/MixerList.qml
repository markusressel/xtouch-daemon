// The rows of the mixer, one under the other, the sections under their headings; it scrolls up and down with the
// wheel (over a volume bar, the wheel changes the volume). In a wide window the rows keep a width that reads well, in
// the middle; in a narrow one (`narrow`) a row takes two lines. It builds only the rows in view, and tells the backend
// which ones those are, so only they are metered. Rows come and go one by one.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

ListView {
    id: bank
    required property QtObject mixer
    property bool compact: false
    readonly property bool narrow: width < Theme.size.mixerNarrow
    property Item dragLayer: null
    // the column of the rows: as wide as the window lets it be, up to a width that reads well
    readonly property real column: Math.min(width - 2 * Theme.space.l, Theme.size.mixerContentMaximum)
    readonly property real columnX: (width - column) / 2


    objectName: "bank"
    spacing: 0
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

    header: Item {
        width: bank.width
        height: Theme.space.s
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
            SectionDivider { key: holder.key; row: holder.row; mixer: bank.mixer }
        }
        Component {
            id: strip
            MixerRow {
                key: holder.key
                row: holder.row
                mixer: bank.mixer
                compact: bank.compact
                narrow: bank.narrow
                dragLayer: bank.dragLayer
            }
        }
    }
}
