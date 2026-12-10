// Help > About: the icon, name, version and description of the project, its links and license, and what the GUI runs
// on (`shell.about`). A card centered on the window over the dimmed window, like the questions of `DialogHost`; Esc,
// Close or a click outside closes it.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch

Popup {
    id: dialog
    required property QtObject shell
    readonly property var about: shell.about
    objectName: "about_dialog"

    // centered on the window, whatever opened it
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    padding: Theme.space.l
    width: Math.min(Theme.size.dialogWidth, parent ? parent.width - 2 * Theme.space.l : Theme.size.dialogWidth)

    onOpened: closeButton.forceActiveFocus()

    ColumnLayout {
        width: dialog.availableWidth
        spacing: Theme.space.s

        Image {
            Layout.alignment: Qt.AlignHCenter
            source: dialog.shell.logo
            sourceSize: Qt.size(Theme.size.appIcon, Theme.size.appIcon)
        }
        Label {
            objectName: "about_name"
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: dialog.about.name
            font.pointSize: Theme.fontSize.section
            font.bold: true
        }
        Label {
            objectName: "about_version"
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: "Version " + dialog.about.version
            color: Theme.colors.text_muted
        }
        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: dialog.about.description
            wrapMode: Text.Wrap
        }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: Theme.space.s
            spacing: Theme.space.s
            Button {
                objectName: "about_homepage"
                text: "GitHub"
                icon.source: "image://icon/github"
                focusPolicy: Qt.NoFocus
                onClicked: Qt.openUrlExternally(dialog.about.homepage)
            }
            Button {
                objectName: "about_issues"
                text: "Report an issue"
                icon.source: "image://icon/bug-outline"
                focusPolicy: Qt.NoFocus
                onClicked: Qt.openUrlExternally(dialog.about.issues)
            }
        }
        Label {
            Layout.fillWidth: true
            Layout.topMargin: Theme.space.s
            horizontalAlignment: Text.AlignHCenter
            text: "License: " + dialog.about.license
            color: Theme.colors.text_muted
            font.pointSize: Theme.fontSize.caption
        }
        // selectable, to paste into a bug report
        TextEdit {
            objectName: "about_runtime"
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            readOnly: true
            selectByMouse: true
            text: dialog.about.name + " " + dialog.about.version + " · " + dialog.about.runtime
            color: Theme.colors.text_muted
            selectionColor: Theme.colors.accent
            font.pointSize: Theme.fontSize.caption
        }
        RowLayout {
            Layout.topMargin: Theme.space.s
            Item { Layout.fillWidth: true }
            Button {
                id: closeButton
                objectName: "about_close"
                text: "Close"
                highlighted: true
                onClicked: dialog.close()
            }
        }
    }
}
