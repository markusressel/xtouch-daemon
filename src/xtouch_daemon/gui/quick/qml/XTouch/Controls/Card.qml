// A card on the window: raised, with a line around it; in the accent while it is the one picked, in the error color
// while it has a problem. Its children go into `content` (a column).
import QtQuick
import XTouch

Rectangle {
    id: card
    property bool picked: false
    property bool problem: false
    readonly property alias hovered: hover.hovered
    default property alias content: column.data
    property alias spacing: column.spacing
    property int padding: Theme.space.m

    implicitWidth: column.implicitWidth + 2 * padding
    implicitHeight: column.implicitHeight + 2 * padding
    radius: Theme.radius.large
    color: Theme.colors.raised
    border.width: picked || problem ? Theme.focusWidth : 1
    border.color: problem ? Theme.colors.error : picked ? Theme.colors.accent : Theme.colors.border
    Behavior on color { ColorFade {} }
    Behavior on border.color { ColorFade {} }

    HoverHandler { id: hover }
    // the line of a card under the mouse: at once, as the mouse moves (a pick or a problem fades in); it is above
    // the content (`z: 1`), so a child that fills the card doesn't cover it
    Rectangle {
        anchors.fill: parent
        z: 1
        radius: card.radius
        color: "transparent"
        border.width: 1
        border.color: Theme.colors.control_border
        visible: card.hovered && !card.picked && !card.problem
    }

    Column {
        id: column
        x: card.padding
        y: card.padding
        width: card.width - 2 * card.padding
        spacing: Theme.space.s
    }
}
