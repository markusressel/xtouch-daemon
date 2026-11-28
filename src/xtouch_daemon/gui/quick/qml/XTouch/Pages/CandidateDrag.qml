// The drag of a candidate of a card to another place in its stack. The row dragged follows the mouse (`dy`), the rows
// around it slide aside to make room (`offsets`), and when it is let go it settles where it lands, then the model
// moves (`slots.reorder`). A row asks `shiftOf(index)` how far to move and `animates(index)` whether it may animate.
//
// The rows tell it what happens with `start(index)`, `move(dy)` and `end()`; the list of the card is where it finds
// the rows (`list.itemAtIndex`), their y and their height.
import QtQuick
import XTouch

QtObject {
    id: drag
    // the list of the rows of the card, and which of them are candidates (the dark end of the rail is no candidate)
    required property ListView list
    required property int candidates
    required property QtObject slots
    required property int number

    // the index of the row dragged, -1 while none is
    property int from: -1
    // the index it would land on
    property int to: -1
    // how far the row dragged was moved from where it was, clamped to the stack
    property real dy: 0
    // how far each row moves aside, by index (empty while none does)
    property var offsets: []
    // the row was let go and slides to where it lands, before the model moves
    property bool settling: false
    // rows jump instead of sliding: the model has just moved them, and they are in their new place already
    property bool instant: false
    // the time the settling takes (the slide of a row), and a little more: the last frames of the slide
    readonly property int settleTime: Theme.resize + 30

    // how far the row at `index` is from where the list has it: the row dragged follows the mouse, the others slide
    function shiftOf(index) {
        if (index === from && !settling)
            return dy
        return offsets[index] || 0
    }

    // whether the row at `index` slides to its place (the row dragged follows the mouse at once)
    function animates(index) {
        return !instant && !(index === from && !settling)
    }

    function start(index) {
        settling = false
        from = index
        to = index
        dy = 0
        offsets = []
        slots.pickRow(number, index)
    }

    function move(delta) {
        const items = candidateItems()
        if (from < 0 || !items.length)
            return
        const item = items[from]
        const first = items[0].y
        const last = items[items.length - 1].y + items[items.length - 1].height
        dy = Math.max(first - item.y, Math.min(last - item.y - item.height, delta))
        const center = item.y + item.height / 2 + dy
        let target = from
        for (let i = 0; i < items.length; i++)
            if (center >= items[i].y && center < items[i].y + items[i].height)
                target = i
        if (target !== to) {
            to = target
            offsets = layout(items, from, target)
        }
    }

    // let go: the row slides to where it lands (back to where it was, when it did not change places), then it is done
    function end() {
        if (from < 0)
            return
        settling = true
        if (to === from)
            offsets = []
        if (Theme.resize === 0)
            commit()
        else
            settle.restart()
    }

    function commit() {
        if (from < 0)
            return
        const source = from
        const target = to
        instant = true
        from = -1
        to = -1
        dy = 0
        offsets = []
        settling = false
        if (source !== target)
            slots.reorder(number, source, target)
        // the rows have their new places once the model has moved and the bindings are worked out, which is after
        // this function: only then they may slide again
        Qt.callLater(() => instant = false)
    }

    // the rows of the candidates, none of them when a row is not made (yet)
    function candidateItems() {
        const found = []
        for (let i = 0; i < candidates; i++) {
            const item = list.itemAtIndex(i)
            if (!item)
                return []
            found.push(item)
        }
        return found
    }

    // by how much each candidate moves aside when the one at `source` goes to `target`
    function layout(items, source, target) {
        const order = items.map((_, i) => i)
        order.splice(target, 0, order.splice(source, 1)[0])
        const result = items.map(() => 0)
        let top = items.length ? items[0].y : 0
        for (const i of order) {
            result[i] = top - items[i].y
            top += items[i].height
        }
        return result
    }

    readonly property Timer settleTimer: Timer {
        id: settle
        interval: drag.settleTime
        onTriggered: drag.commit()
    }
}
