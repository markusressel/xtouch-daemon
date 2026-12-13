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


    // the row the mouse rests on, after `Theme.focusDelay`: the rows not related to it dim (`MixerRow.relation`)
    property string focusKey: ""
    property var focusLinks: []
    // the row under the mouse now, and the drags under way (no row dims while one runs)
    property string hoverKey: ""
    property var hoverLinks: []
    property int drags: 0
    function hover(key, links, on) {
        if (on && links.length > 0) {
            hoverKey = key
            hoverLinks = links
        } else if (on || hoverKey === key) {
            hoverKey = ""
            hoverLinks = []
        } else {
            return
        }
        rest.restart()
    }
    function setBusy(on) {
        drags = Math.max(0, drags + (on ? 1 : -1))
        if (drags > 0) {
            focusKey = ""
            focusLinks = []
        } else {
            rest.restart()
        }
    }
    Timer {
        id: rest
        interval: Theme.focusDelay
        onTriggered: {
            bank.focusLinks = bank.drags > 0 ? [] : bank.hoverLinks
            bank.focusKey = bank.drags > 0 ? "" : bank.hoverKey
        }
    }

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
    // a row that moves to another channel glides there
    move: SlideTransition { axes: "y" }

    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    header: Item {
        width: bank.width
        height: Theme.space.s
    }

    // the list puts each row at the left: the row is in the middle inside it
    delegate: Item {
        id: holder
        required property int index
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
            // row is undefined while the row goes
            sourceComponent: holder.row?.header ? divider : holder.row?.card ? card : strip
        }

        Component {
            id: divider
            SectionDivider { key: holder.key; row: holder.row; mixer: bank.mixer; first: holder.index === 0 }
        }
        Component {
            id: card
            CardRow {
                key: holder.key
                row: holder.row
                mixer: bank.mixer
                compact: bank.compact
                narrow: bank.narrow
            }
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
                host: bank
            }
        }
    }
}
