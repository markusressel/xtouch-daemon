// The footer of the window, from the left: the problems, the sound server, the status line (or the tip of what the
// mouse is over), the restart of the service, what the device runs, where the preview shows, undo and redo, revert and
// save. What it shows is `app.shell`; it decides nothing.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Chrome {
    id: footer
    required property QtObject app
    readonly property QtObject shell: app.shell
    readonly property var bar: shell.bar

    objectName: "footer"
    edge: "top"
    implicitHeight: Theme.controlHeight + 2 * Theme.space.m

    RowLayout {
        anchors { fill: parent; leftMargin: Theme.space.xl; rightMargin: Theme.space.xl }
        spacing: Theme.space.s

        ProblemsButton { shell: footer.shell }

        AudioPill { audio: footer.bar.audio; details: footer.shell.audioPopover }

        // the status line, or the tip of what the mouse is over
        FadeText {
            objectName: "status"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: footer.shell.hoverTip !== "" ? footer.shell.hoverTip : footer.shell.statusText
            color: Theme.colors.text_muted
            font.pointSize: Theme.fontSize.caption
            elide: Text.ElideRight
        }

        Button {
            objectName: "restart_button"
            visible: opacity > 0
            opacity: footer.bar.restart ? 1 : 0
            Behavior on opacity { NumberFade {} }
            text: "Restart the service"
            icon.source: "image://icon/restart"
            property string tip: "Restart the service: the daemon takes the sections a reload does not take."
            onClicked: footer.shell.restartService()
        }

        Pill {
            id: changes
            objectName: "changes_pill"
            clickable: true
            tone: footer.bar.changes.tone
            text: footer.bar.changes.text
            property string tip: footer.bar.changes.tip
            onClicked: changesPopover.toggle()
            DetailsPopover {
                id: changesPopover; anchor: changes; details: footer.shell.changesPopover; objectName: "changes_details"
            }
        }

        PreviewPlaces {
            places: footer.bar.places
            shown: footer.bar.previewShown
            Layout.rightMargin: Theme.space.s
            onPicked: id => footer.shell.setPlace(id)
        }

        IconButton {
            objectName: "undo_button"
            iconName: "undo"
            tip: "Undo (Ctrl+Z)"
            enabled: footer.shell.enabledMap.undo
            focusPolicy: Qt.NoFocus
            onClicked: footer.shell.undo()
        }
        IconButton {
            objectName: "redo_button"
            iconName: "redo"
            tip: "Redo (Ctrl+Shift+Z)"
            enabled: footer.shell.enabledMap.redo
            focusPolicy: Qt.NoFocus
            onClicked: footer.shell.redo()
        }
        Button {
            objectName: "revert_button"
            text: "Revert"
            icon.source: "image://icon/file-undo-outline"
            enabled: footer.shell.enabledMap.revert
            property string tip: "Drop the changes and read the file again (Undo brings them back)"
            onClicked: footer.shell.revert()
        }
        Button {
            objectName: "save_button"
            text: "Save and apply"
            icon.source: "image://icon/content-save"
            highlighted: true
            enabled: footer.shell.enabledMap.save
            property string tip: "Write the file and reload the daemon (Ctrl+S)"
            onClicked: footer.shell.save()
        }
    }
}
