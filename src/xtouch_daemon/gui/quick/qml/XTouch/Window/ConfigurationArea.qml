// What the window edits: the rail at the left, over the pages two banners (what the daemon said about the preview, and
// the file that changed on disk), and the pages. A page is built when it is first shown and kept after.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls
import XTouch.Pages

Item {
    id: config
    required property QtObject app
    readonly property QtObject shell: app.shell
    // the space of the banners at the right, so they end before the scroll bar of the page
    readonly property real bannerMargin: Theme.space.xl

    Rail {
        id: rail
        app: config.app
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
    }

    // a page starts at the rail and keeps the room it wants itself: `Theme.space.s` beside and above its first thing,
    // as the first button of the rail
    ColumnLayout {
        anchors { left: rail.right; right: parent.right; top: parent.top; bottom: parent.bottom }
        spacing: Theme.space.s

        BannerReveal {
            objectName: "preview_message"
            tone: "bad"
            shown: config.shell.bar.message !== ""
            text: config.shell.bar.message
            Layout.fillWidth: true
            // a banner keeps room from the edge; the pages start where the first button of the rail does
            Layout.topMargin: Theme.space.s
            Layout.leftMargin: Theme.space.s
            Layout.rightMargin: config.bannerMargin
        }
        BannerReveal {
            objectName: "disk_bar"
            tone: "warn"
            shown: config.shell.diskMessage !== ""
            text: config.shell.diskMessage
            Layout.fillWidth: true
            Layout.topMargin: config.shell.bar.message !== "" ? 0 : Theme.space.s
            Layout.leftMargin: Theme.space.s
            Layout.rightMargin: config.bannerMargin
            Row {
                spacing: Theme.space.xs
                Button {
                    objectName: "disk_reload"
                    text: "Reload"
                    icon.source: "image://icon/file-refresh-outline"
                    property string tip: "Read the file again and drop the changes here (Undo brings them back)"
                    onClicked: config.shell.reload()
                }
                Button {
                    objectName: "disk_keep"
                    text: "Keep mine"
                    property string tip: "Go on with the changes here: Save and apply overwrites the file on disk"
                    onClicked: config.shell.keepMine()
                }
            }
        }
        BannerReveal {
            objectName: "outdated_bar"
            tone: "warn"
            shown: config.shell.outdatedMessage !== ""
            text: config.shell.outdatedMessage
            Layout.fillWidth: true
            Layout.topMargin: config.shell.bar.message !== "" || config.shell.diskMessage !== "" ? 0 : Theme.space.s
            Layout.leftMargin: Theme.space.s
            Layout.rightMargin: config.bannerMargin
        }

        Item {
            id: pages
            Layout.fillWidth: true
            Layout.fillHeight: true

            component PageHolder: KeptLoader {
                required property string name
                readonly property bool current: config.app.page === name
                objectName: "page_" + name
                area: pages
                // built (over several frames) when first shown, kept after; a skeleton shows while it builds
                shown: current
                lazy: true
                placeholder: Skeleton { rows: 10; padding: Theme.space.l }
                // the page picked fades in, fast at the start; the page left goes at once, so the two never
                // show through each other
                opacity: current ? 1 : 0
                visible: opacity > 0
                Behavior on opacity {
                    enabled: current
                    NumberAnimation { duration: Theme.fade; easing.type: Easing.OutCubic }
                }
            }

            PageHolder { name: "mixer"; sourceComponent: MixerPage { app: config.app } }
            PageHolder { name: "slots"; sourceComponent: SlotsPage { app: config.app } }
            PageHolder { name: "channels"; sourceComponent: ChannelsPage { app: config.app } }
            PageHolder { name: "states"; sourceComponent: StatesPage { app: config.app } }
            PageHolder { name: "settings"; sourceComponent: SettingsPage { app: config.app } }
        }
    }
}
