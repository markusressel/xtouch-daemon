// One table of a list (see `TablesField`): what it is in a line, and what it needs and its range below; open, its options
// (`EntryBody`). It has a grip to drag it (`EntryGrip`), a pencil and a trash can.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Rectangle {
    id: card
    required property var field
    required property int position
    required property var entry
    readonly property QtObject form: field.form
    readonly property var columns: field.spec.columns
    readonly property bool open: field.opened === position
    readonly property var summary: form.entrySummary(field.spec.name, entry)

    objectName: "entry_" + field.spec.name + "_" + position
    implicitHeight: body.implicitHeight + 2 * Theme.space.s
    height: implicitHeight
    radius: Theme.radius.medium
    color: Theme.colors.sunken
    border.width: card.activeFocus || open ? Theme.focusWidth : 1
    border.color: card.activeFocus || open ? Theme.colors.accent : Theme.colors.border
    Behavior on border.color { ColorFade {} }
    Behavior on implicitHeight { ResizeAnimation {} }
    activeFocusOnTab: true
    clip: true

    function toggle() { field.opened = open ? -1 : position }
    function setOpen(shown) { field.opened = shown ? position : (open ? -1 : field.opened) }

    Keys.onPressed: event => {
        if (event.modifiers & Qt.ControlModifier && event.key === Qt.Key_Up) { field.move(position, -1); event.accepted = true }
        else if (event.modifiers & Qt.ControlModifier && event.key === Qt.Key_Down) { field.move(position, 1); event.accepted = true }
        else if (event.key === Qt.Key_Escape && open) { setOpen(false); card.forceActiveFocus(); event.accepted = true }
    }
    TapHandler { onTapped: card.forceActiveFocus(); onDoubleTapped: card.toggle(); gesturePolicy: TapHandler.ReleaseWithinBounds }

    // where a dragged entry would land
    Rectangle {
        visible: field.dropAt === position
        width: parent.width
        height: 3
        y: -Theme.space.xs / 2 - 2
        color: Theme.colors.accent
    }

    Column {
        id: body
        x: Theme.space.s
        y: Theme.space.s
        width: parent.width - 2 * Theme.space.s
        spacing: Theme.space.s

        Row {
            id: head
            width: parent.width
            spacing: Theme.space.s

            EntryGrip {
                id: handle
                objectName: "handle_" + card.position
                entryCard: card
                tip: card.form.tools.words.dragTip
                onDragged: y => card.field.dragTo(y)
                onReleased: card.field.release(card.position)
            }

            Column {
                width: parent.width - handle.width - actions.width - 2 * parent.spacing
                Label {
                    width: parent.width
                    text: card.summary.title
                    font.bold: true
                    wrapMode: Text.Wrap
                    color: Theme.colors.text
                }
                Repeater {
                    model: card.summary.lines
                    Label {
                        required property string modelData
                        width: parent.width
                        text: modelData
                        wrapMode: Text.Wrap
                        font.pointSize: Theme.fontSize.caption
                        color: Theme.colors.text_muted
                    }
                }
            }

            Row {
                id: actions
                IconButton {
                    objectName: "edit_" + card.position
                    iconName: "pencil"
                    tip: "Edit it (or a double click)"
                    checkable: true
                    checked: card.open
                    onClicked: card.setOpen(!card.open)
                }
                IconButton {
                    objectName: "remove_" + card.position
                    iconName: "delete-outline"
                    tip: "Remove it"
                    onClicked: card.field.remove(card.position)
                }
            }
        }

        Reveal {
            width: parent.width
            shown: card.open
            EntryBody {
                width: parent.width
                field: card.field
                position: card.position
                entry: card.entry
                columns: card.open ? card.columns : []
            }
        }
    }
}
