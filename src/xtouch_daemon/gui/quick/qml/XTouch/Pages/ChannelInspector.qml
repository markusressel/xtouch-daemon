// The right of the page Channels: what the channel or pool picked is (its type, its id, where it is used), and its form.
// A form is for every channel of its type, so another channel of the same type changes the form in place; one of
// another type cross-fades into the form of that type. A form is made, over several frames, when it first shows (a
// skeleton shows while it builds) and kept.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
import XTouch.Device
import XTouch.Forms

InspectorPane {
    id: pane
    required property QtObject channels
    readonly property var info: channels.inspector

    objectName: "channel_inspector"
    dipKey: channels.current

    Connections {
        target: pane.channels
        function onRenameRequested() { title.focusId() }
    }

    EntryTitle {
        id: title
        width: parent.width
        prefix: "channel"
        title: pane.info.title
        idShown: pane.info.mine
        idText: pane.info.name
        reason: pane.channels.idProblem
        tip: "The id: it names the channel in slots, conditions and Home Assistant"
        onRenamed: name => pane.channels.rename(name)
    }

    RichFadeText {
        objectName: "channel_about"
        width: parent.width
        markup: pane.channels.tools.help(pane.info.about, Theme.mode, pane.info.link)
    }

    UsedBy {
        objectName: "channel_used_by"
        backend: pane.channels
        where: pane.info.where
        none: pane.info.none
        width: parent.width
        onSlotPicked: slot => pane.slotPicked(slot)
    }

    ProblemText {
        objectName: "channel_problem"
        width: parent.width
        text: pane.channels.shownForm.rest.join("\n")
    }

    // the forms of all types, one on top of the other: the one of the entry picked shows, the others are hidden
    Item {
        id: stack
        objectName: "channel_forms"
        width: parent.width
        // the form shown (set by its holder), the height of the stack follows it (a skeleton's while it builds). While
        // a form builds before its skeleton shows, the stack keeps the height it had, so the page doesn't jump.
        property Item shownHolder: null
        property real keptHeight: 0
        height: shownHolder && shownHolder.sized ? shownHolder.contentHeight : keptHeight
        onHeightChanged: keptHeight = height
        Behavior on height { ResizeAnimation {} }

        Repeater {
            model: pane.channels.formKeys
            KeptLoader {
                id: holder
                required property string modelData
                objectName: "form_" + modelData
                area: stack
                fillHeight: false
                shown: modelData === pane.info.formKey
                lazy: true
                placeholder: Skeleton { rows: 8; titled: false }
                opacity: shown ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.fade; easing.type: Easing.InOutQuad } }
                sourceComponent: FormView {
                    width: holder.width
                    form: pane.channels.formOf(holder.modelData)
                    preview: previews
                }
                Binding { target: stack; property: "shownHolder"; value: holder; when: holder.shown; restoreMode: Binding.RestoreNone }
            }
        }
    }

    // what a form shows beside the options of a group about a part of the strip
    Component {
        id: previews
        Item {
            id: slot
            // `FormView` sets the part right after the item is made, so what shows is loaded once it is known
            property string part
            implicitWidth: drawing.item ? drawing.item.implicitWidth : 0
            implicitHeight: drawing.item ? drawing.item.implicitHeight : 0
            Loader {
                id: drawing
                active: slot.part !== ""
                sourceComponent: PartPreview { model: pane.channels.partModel(slot.part) }
            }
        }
    }
}
