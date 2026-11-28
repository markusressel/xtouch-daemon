// The left pane of the pages Channels and States: a card around the list of entries and the buttons under it, with
// room on all sides (nothing of it touches the handle of the panes). `minimumWidth` is what its buttons need: the
// pane doesn't get narrower, so none of them is cut off.
import QtQuick
import QtQuick.Layouts
import XTouch

Item {
    id: pane
    default property alias content: column.data
    readonly property real padding: Theme.space.s
    readonly property real minimumWidth: column.implicitWidth + 2 * padding + card.anchors.leftMargin

    Rectangle {
        id: card
        objectName: "entry_card"
        anchors.fill: parent
        anchors.leftMargin: Theme.space.s
        anchors.bottomMargin: Theme.space.s
        radius: Theme.radius.large
        color: Theme.colors.raised
        border.color: Theme.colors.border

        ColumnLayout {
            id: column
            anchors.fill: parent
            anchors.margins: pane.padding
            spacing: Theme.space.s
        }
    }
}
