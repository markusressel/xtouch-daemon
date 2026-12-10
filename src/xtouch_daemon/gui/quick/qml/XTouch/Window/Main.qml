// The window: the menus on top, the footer at the bottom, and between them the panels Device and Log (`PanelArea`)
// around the configuration (`ConfigurationArea`: the rail and its pages). The shell (`app.shell`) says what the menus
// and the footer show and do; this file has the menu bar, the footer, the keys and the dialogs.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQml
import XTouch
import XTouch.Controls

ApplicationWindow {
    id: window
    required property QtObject app
    readonly property QtObject shell: app.shell

    objectName: "window"
    title: shell.title
    // the size it opens with, as far as the screen allows
    width: Math.min(Theme.size.windowWidth, Screen.desktopAvailableWidth)
    height: Math.min(Theme.size.windowHeight, Screen.desktopAvailableHeight)
    visible: true

    menuBar: AppMenuBar { id: menuBar; app: window.app }
    footer: Footer { app: window.app }

    onClosing: close => { if (!shell.closeAllowed()) close.accepted = false }
    Component.onCompleted: shell.attach(window, Theme.backend)

    Connections {
        target: window.shell
        function onCloseRequested() { window.close() }
        function onKeysRequested() { keysPopover.open() }
        function onAboutRequested() {
            aboutLoader.active = true
            aboutLoader.item.open()
        }
    }

    // the keys of the menus, wherever the focus is in the application
    Instantiator {
        model: window.shell.shortcuts
        delegate: Shortcut {
            required property var modelData
            sequence: modelData.sequence
            context: Qt.ApplicationShortcut
            enabled: window.shell.enabledMap[modelData.id]
            onActivated: window.shell.trigger(modelData.id)
        }
    }

    // opened by a key, not by its anchor: a press on the menu bar closes it too
    DetailsPopover {
        id: keysPopover; anchor: menuBar; details: window.shell.keysPopover; objectName: "keys_details"
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    }
    DialogHost { dialogs: window.shell.dialogs }
    // built when it opens the first time
    Loader {
        id: aboutLoader
        active: false
        sourceComponent: AboutDialog { shell: window.shell }
    }

    PanelArea {
        id: panels
        app: window.app
        main: window
        anchors.fill: parent

        ConfigurationArea { anchors.fill: parent; app: window.app }
    }
}
