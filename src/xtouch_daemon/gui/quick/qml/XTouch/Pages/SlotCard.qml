// The card of a slot: its name with the buttons to add and remove a candidate, and its candidates on a rail. A press
// beside the candidates picks the slot alone. A candidate is dragged by its row (`CandidateDrag` keeps the drag). Up and
// Down pick the row above and under, Ctrl+Up and Ctrl+Down move the candidate picked.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Rectangle {
    id: card
    required property QtObject slots
    required property QtObject slotCard
    readonly property int number: slotCard.number
    readonly property int candidates: slotCard.candidates
    readonly property alias list: list
    // the drag of a candidate to another place in the stack
    readonly property CandidateDrag drag: CandidateDrag {
        list: list
        candidates: card.candidates
        slots: card.slots
        number: card.number
    }
    readonly property real padding: Theme.space.s
    objectName: "card_" + number

    // the list animates its height (`AnimatedList`): the card follows it, a second animation would run after it
    implicitHeight: header.height + list.height + 2 * padding + Theme.space.xs
    height: implicitHeight
    radius: Theme.radius.large
    color: Theme.colors.raised
    border.width: slotCard.picked || slotCard.problem !== "" ? Theme.focusWidth : 1
    border.color: slotCard.problem !== "" ? Theme.colors.error : slotCard.picked ? Theme.colors.accent : Theme.colors.border
    Behavior on color { ColorFade {} }
    Behavior on border.color { ColorFade {} }

    HoverHandler { id: hover }
    // the line of a card under the mouse: at once, as the mouse moves (a pick or a problem fades in)
    Rectangle {
        objectName: "hoverLine"
        anchors.fill: parent
        z: 1
        radius: card.radius
        color: "transparent"
        border.width: 1
        border.color: Theme.colors.control_border
        visible: hover.hovered && !slotCard.picked && slotCard.problem === ""
    }
    // a press on the card beside its candidates picks the slot alone
    MouseArea {
        anchors.fill: parent
        z: -1
        onPressed: card.slots.pickSlot(card.number)
    }
    HoverTip { text: card.slotCard.problem; z: -2 }

    Item {
        id: header
        x: card.padding
        y: card.padding
        width: card.width - 2 * card.padding
        height: Theme.controlHeight
        Text {
            anchors.verticalCenter: parent.verticalCenter
            x: Theme.space.xs
            text: "Slot " + card.number
            color: Theme.colors.slot
            font.bold: true
            font.pointSize: Theme.fontSize.body
        }
        Row {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            IconButton {
                objectName: "add_" + card.number
                iconName: "plus"
                tip: "Add a candidate (at the end; Ctrl+Up moves it up)"
                onClicked: card.slots.add(card.number)
            }
            IconButton {
                objectName: "remove_" + card.number
                iconName: "delete-outline"
                tip: "Remove the candidate picked (Del)"
                onClicked: card.slots.remove(card.number)
            }
        }
    }

    AnimatedList {
        id: list
        objectName: "list_" + card.number
        x: card.padding
        y: header.y + header.height
        width: card.width - 2 * card.padding
        activeFocusOnTab: true
        model: card.slotCard.rows
        instant: card.drag.instant

        onActiveFocusChanged: card.slots.cardFocus(card.number, activeFocus)

        // Up and Down pick the row above and under, with Ctrl the candidate picked moves (the backend keeps both
        // within the card)
        Keys.onPressed: event => {
            const up = event.key === Qt.Key_Up
            if (!up && event.key !== Qt.Key_Down)
                return
            event.accepted = true
            const step = up ? -1 : 1
            if (event.modifiers & Qt.ControlModifier)
                card.slots.moveCandidate(card.number, step)
            else
                card.slots.pickStep(card.number, step)
        }

        delegate: SlotRow {
            width: ListView.view.width
            height: implicitHeight
            owner: card
            drag: card.drag
            slots: card.slots
            current: card.slotCard.current === index
        }
    }
}
