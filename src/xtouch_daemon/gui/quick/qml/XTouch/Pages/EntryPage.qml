// A page with a list of entries on the left (Add, Duplicate, Remove under it) and what the one picked is on the right:
// Channels and States. The two panes have a handle that keeps its place. `entries` is the backend of the page
// (`EntryPageBackend`), `entity` is what an entry is (`channel`, `state`: it names the items and gives the color of the
// list). The inspector goes in as the child of the page; `trailing` adds an item at the right of each entry.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Item {
    id: page
    required property QtObject app
    required property QtObject entries
    required property string entity
    required property string heading
    // the tip of Remove
    required property string removeTip
    property Component trailing: null
    default property alias inspector: split.panes
    readonly property alias list: list

    // a page of an entry that shows a slot sends the window to the page Slots
    function showSlot(slot) {
        app.slots.selectSlot(slot)
        app.showPage("slots")
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: Theme.space.s
        spacing: Theme.space.s

        SectionHeader {
            text: page.heading
            Layout.leftMargin: Theme.space.m
        }
        RichFadeText {
            objectName: page.entity + "s_hint"
            markup: page.entries.tools.help(page.entries.hint, Theme.mode, page.entries.hintLink, "")
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space.m
            Layout.rightMargin: Theme.space.l
        }
        Reveal {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space.m
            Layout.rightMargin: Theme.space.l
            shown: page.entries.start !== ""
            RichFadeText {
                objectName: page.entity + "s_start"
                width: parent.width
                markup: page.entries.tools.help(page.entries.start, Theme.mode, "", "")
            }
        }

        PaneSplit {
            id: split
            objectName: page.entity + "_panes"
            Layout.fillWidth: true
            Layout.fillHeight: true
            share: page.entries.pane.share
            // the buttons under the list are never cut off
            minimumFirst: Math.max(160, pane.minimumWidth)
            onMoved: share => page.entries.pane.share = share
            onReleased: page.entries.pane.keep()

            EntryPane {
                id: pane
                EntryList {
                    id: list
                    objectName: page.entity + "_list"
                    model: page.entries.entries
                    current: page.entries.current
                    currentRow: page.entries.currentIndex
                    entity: page.entity
                    trailing: page.trailing
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    onPicked: key => page.entries.pick(key)
                    onStepped: direction => page.entries.step(direction)
                    onActiveFocusChanged: page.entries.listFocus(activeFocus)
                }
                EntryButtons {
                    id: buttons
                    canDuplicate: page.entries.canEdit
                    canRemove: page.entries.canEdit
                    removeTip: page.removeTip
                    onAddClicked: addMenu.toggle()
                    onDuplicateClicked: page.entries.duplicate()
                    onRemoveClicked: page.entries.remove()
                }
            }
        }
    }

    ActionMenu {
        id: addMenu
        objectName: page.entity + "_add_menu"
        anchor: buttons.addButton
        onAboutToShow: sections = page.entries.addEntries()
        onTriggered: action => page.entries.add(action)
    }
}
