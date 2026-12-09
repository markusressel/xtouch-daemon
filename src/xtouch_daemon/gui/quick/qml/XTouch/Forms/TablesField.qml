// A list of tables (the devices of a strip, its profiles): a card per entry that says what it is and opens into its
// options (one open at a time); a grip to move it (drag, or Ctrl+Up and Ctrl+Down), a pencil to open it (or a double
// click) and a trash can to remove it. "Add" adds an entry that is in the file only once it has something in it.
// What a change makes of the list is decided by the tools of the form (`forms/tables.py`): each gives the entries (with
// the new, still empty ones), what is written and which entry is open.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: tables
    // the entries as the user sees them: the file's, and the new ones that are still empty
    property var draft: []
    readonly property var entries: form.tools.tableSynced(draft, shown ?? [])
    property int opened: -1
    // where a dragged entry would land: before the entry of this index, -1 while nothing is dragged
    property int dropAt: -1

    implicitHeight: column.implicitHeight

    // the result of a change: the draft, the open entry, and what goes into the file
    function apply(result) {
        draft = result.entries
        opened = result.opened
        commit(result.written)
    }

    function put(index, name, value) {
        apply(form.tools.tablePut(entries, opened, index, name, value))
    }

    // a pick brought more than its value (a device of another profile of its card brings the card): true if it did
    function pick(index, extra) {
        const result = form.tools.tablePick(entries, opened, index, extra)
        if (result.brought) apply(result)
        return result.brought
    }

    function add() {
        const result = form.tools.tableAdd(entries, opened)
        draft = result.entries
        opened = result.opened
    }

    function remove(index) {
        apply(form.tools.tableRemove(entries, opened, index))
    }

    function move(index, delta) {
        const target = Math.max(0, Math.min(entries.length - 1, index + delta))
        apply(form.tools.tableMove(entries, opened, index, delta))
        // the moved card is a new item once the list has changed: the focus follows it then
        Qt.callLater(() => { const entry = list.itemAtIndex(target); if (entry) entry.forceActiveFocus() })
    }

    // the grip of an entry is dragged to `y` (in the list): the entry lands before the first whose middle is below it
    function dragTo(y) {
        let at = list.count
        for (let i = 0; i < list.count; i++) {
            const other = list.itemAtIndex(i)
            if (other && other.y + other.height / 2 > y) { at = i; break }
        }
        dropAt = at
    }

    // the grip of the entry at `index` was let go: it lands where it was dragged to
    function release(index) {
        const before = dropAt
        dropAt = -1
        if (before >= 0 && before !== index && before !== index + 1) apply(form.tools.tableDrop(entries, opened, index, before))
    }

    Column {
        id: column
        width: parent.width
        spacing: Theme.space.xs

        AnimatedList {
            id: list
            width: parent.width
            spacing: Theme.space.xs
            model: tables.entries.length

            delegate: TableEntry {
                required property int index
                width: ListView.view.width
                field: tables
                position: index
                entry: tables.entries[index] ?? ({})
            }
        }

        // what an empty list means (from the backend), e.g. that the parts name what a custom channel controls
        Reveal {
            width: parent.width
            shown: tables.entries.length === 0 && tables.placeholder !== ""
            FadeText {
                objectName: "empty_" + tables.spec.name
                width: parent.width
                wrapMode: Text.Wrap
                color: Theme.colors.text_muted
                text: tables.placeholder
            }
        }

        Button {
            objectName: "add_" + tables.spec.name
            icon.source: "image://icon/plus"
            text: "Add"
            onClicked: tables.add()
        }
    }
}
