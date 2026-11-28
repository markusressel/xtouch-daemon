// A row of a card: a candidate on the rail (`RailNode`; its condition, what it shows and the options of its place in
// `RowRule`; why it did not win in `ReasonBox`), or the dark strip at the end of the rail. Everything that changes
// moves: the node and the dimming animate to their new values, a text fades through, a reason grows in under its row.
// A candidate can be dragged by the card (`body` moves, the rows around it slide aside, see `CandidateDrag.qml`).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: root
    required property var row
    required property string key
    required property int index
    // the card it is in
    required property Item owner
    // the drag of the candidates of the card: which row is dragged and how far every row moves
    required property CandidateDrag drag
    required property QtObject slots
    property bool current: false
    // how many tips of the parts of the row show now (see `HoverTip.group`); the tip of the row waits while it is above 0
    property int tipsOver: 0
    readonly property alias body: body
    readonly property bool dragging: drag.from === index

    // the width of the rail at the left: its line and node, then the row
    readonly property real rail: 24
    // the room above the rule of a row that is no first one: the word `else`
    readonly property real band: row.first ? 0 : elseText.implicitHeight + 2 * Theme.space.xs
    readonly property real nodeY: band + (row.first ? Theme.space.xs : 0) + rule.height / 2
    // the stacking order among the rows of a card: the row dragged is above the rows that slide aside
    readonly property int liftedZ: 10

    implicitHeight: band + (row.first ? Theme.space.xs : 0) + rule.height + reasonBox.height + (row.last ? Theme.space.xs : 0)
    z: dragging ? liftedZ : 0

    // the lists of the row, the same objects while their content is (a row that changes in place gives new ones)
    StableValue { id: stableChips; source: root.row.chips }
    StableValue { id: stableSwatches; source: root.row.swatches }

    Item {
        id: body
        width: root.width
        height: root.height
        y: root.drag.shiftOf(root.index)
        Behavior on y {
            enabled: root.drag.animates(root.index)
            ResizeAnimation {}
        }

        // the tip of the row is under everything else: the parts of the row with a tip of their own are above it, and
        // it waits while one of them shows (`tipsOver`)
        HoverTip { text: root.tipsOver === 0 ? root.row.tip : ""; z: -1 }

        MouseArea {
            objectName: "row_" + root.owner.number + "_" + root.index
            anchors.fill: parent
            onPressed: {
                root.slots.pickRow(root.owner.number, root.index)
                root.owner.list.forceActiveFocus(Qt.MouseFocusReason)
            }
        }

        DragHandler {
            objectName: "drag_" + root.owner.number + "_" + root.index
            enabled: root.row.candidate && root.owner.candidates > 1
            target: null
            xAxis.enabled: false
            cursorShape: active ? Qt.ClosedHandCursor : Qt.ArrowCursor
            onActiveChanged: active ? root.drag.start(root.index) : root.drag.end()
            onActiveTranslationChanged: if (active) root.drag.move(activeTranslation.y)
        }

        // picked
        Rectangle {
            anchors.fill: parent
            anchors.rightMargin: Theme.space.xs
            radius: Theme.radius.pill / 2
            color: Theme.colors.accent_tint
            opacity: root.current ? 1 : 0
            Behavior on opacity { NumberFade {} }
        }

        RailNode {
            anchors.fill: parent
            row: root.row
            railWidth: root.rail
            nodeY: root.nodeY
        }

        Text {
            id: elseText
            visible: !root.row.first
            x: root.rail
            y: Theme.space.xs
            text: "else"
            color: Theme.colors.text_muted
            font.pointSize: Theme.fontSize.body
        }

        RowRule {
            id: rule
            x: root.rail
            y: root.band + (root.row.first ? Theme.space.xs : 0)
            width: body.width - root.rail - Theme.space.s
            row: root.row
            chips: stableChips.value
            swatches: stableSwatches.value
            tipGroup: root
            opacity: root.row.dim
            Behavior on opacity { ResizeAnimation {} }
        }

        // why it did not win: grows in under the rule, and shrinks away
        ReasonBox {
            id: reasonBox
            x: root.rail + Theme.space.m + Theme.space.s
            y: rule.y + rule.height
            room: body.width - x - Theme.space.s
            reason: root.row.reason
            dim: root.row.dim
        }
    }
}
