// The page Settings: a navigation of the sections of the configuration with options of their own, and the page of the
// one picked, which fades through to the next. Each entry of the navigation has a `kind` that says what its page is
// (the table `pages`); an entry can show more than one section (Home Assistant: the MQTT broker and the API).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: page
    required property QtObject app
    readonly property QtObject settings: app.settings
    readonly property alias nav: nav
    // the width of the navigation: its widest entry, with the room of the mark at both sides
    readonly property real navWidth: {
        // built over several frames, a button is there after the count says so: each one added counts again
        void buttons.added
        let most = 0
        for (let at = 0; at < buttons.count; at++) {
            const button = buttons.itemAt(at)
            if (button)
                most = Math.max(most, button.implicitWidth)
        }
        return most + 2 * Theme.space.s
    }
    objectName: "page_settings"

    Item {
        id: nav
        objectName: "settings_nav"
        width: page.navWidth
        height: parent.height

        Rectangle {
            id: mark
            // the button of the page shown (each button says so)
            property Item target: null
            x: Theme.space.s
            y: column.y + (target ? target.y : 0)
            width: target ? target.width : 0
            height: target ? target.height : 0
            radius: Theme.radius.medium
            color: Theme.colors.accent_tint
            Behavior on y { ResizeAnimation {} }
        }

        Column {
            id: column
            x: Theme.space.s
            y: Theme.space.s
            width: parent.width - 2 * Theme.space.s
            spacing: Theme.space.xs
            Repeater {
                id: buttons
                property int added: 0
                model: page.settings.entries
                onItemAdded: added++
                ToolButton {
                    id: button
                    required property var modelData
                    readonly property bool current: page.settings.current === modelData.name
                    objectName: "settings_nav_" + modelData.name
                    width: column.width
                    text: modelData.title
                    horizontalPadding: Theme.space.m
                    // as wide as its icon and its title in bold, as it is when picked: picking another one changes no width
                    implicitWidth: Theme.iconSize.medium + Theme.space.s + Math.ceil(bold.advanceWidth) + leftPadding + rightPadding
                    TextMetrics { id: bold; font.bold: true; text: button.text }
                    contentItem: Row {
                        spacing: Theme.space.s
                        Icon {
                            objectName: "settings_nav_icon_" + button.modelData.name
                            anchors.verticalCenter: parent.verticalCenter
                            name: button.modelData.icon
                            size: Theme.iconSize.medium
                            color: label.color
                        }
                        Label {
                            id: label
                            anchors.verticalCenter: parent.verticalCenter
                            text: button.text
                            color: button.current ? Theme.colors.text : Theme.colors.text_muted
                            font.bold: button.current
                            Behavior on color { ColorFade {} }
                        }
                    }
                    background: Item {}
                    onClicked: page.settings.showSection(modelData.name)
                    Binding { target: mark; property: "target"; value: button; when: button.current; restoreMode: Binding.RestoreNone }
                }
            }
        }

        Divider { vertical: true; anchors.right: parent.right }
    }

    Item {
        id: content
        anchors { left: nav.right; right: parent.right; top: parent.top; bottom: parent.bottom }

        Repeater {
            model: page.settings.entries
            KeptLoader {
                id: holder
                required property var modelData
                objectName: "settings_page_" + modelData.name
                area: content
                // a page is made (over several frames) when it is picked first, then kept
                lazy: true
                placeholder: Skeleton { rows: 6; padding: Theme.space.l }
                shown: page.settings.current === modelData.name
                opacity: shown ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.fade; easing.type: Easing.InOutQuad } }
                // the page of each `kind` of an entry
                readonly property var pages: ({ aliases: aliasesPage, section: sectionPage, plugins: sectionPage })
                sourceComponent: pages[modelData.kind]

                Component { id: aliasesPage; AliasesPane { app: page.app } }
                Component { id: sectionPage; SettingsSection { app: page.app; entry: holder.modelData } }
            }
        }
    }
}
