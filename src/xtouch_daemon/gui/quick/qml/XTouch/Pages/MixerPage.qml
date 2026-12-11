// The page Mixer: the tabs (Playback, Recording, Outputs, Inputs, Cards, each with its number of rows) over the rows of
// the one picked. The backend (`app.mixer`) reads and writes the sound server itself, with or without a daemon; what a
// row shows is its business (`gui/domain/mixer.py`).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: page
    required property QtObject app
    readonly property QtObject mixer: app.mixer
    objectName: "mixer_page"

    Column {
        id: header
        x: Theme.space.s
        y: Theme.space.s
        width: page.width - 2 * Theme.space.s
        spacing: Theme.space.s

        Segmented {
            objectName: "mixer_tabs"
            items: page.mixer.tabs
            onPicked: value => page.mixer.showTab(value)
        }
        Label {
            objectName: "mixer_status"
            visible: page.mixer.status !== ""
            width: parent.width
            text: page.mixer.status
            color: Theme.colors.text_muted
            wrapMode: Text.Wrap
        }
    }

    SmoothScroll {
        id: scroll
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        anchors.topMargin: Theme.space.s
        contentHeight: body.height + endRoom

        Column {
            id: body
            x: Theme.space.s
            width: Math.min(scroll.width - Theme.space.s - Theme.space.l, Theme.size.mixerWidth)
            spacing: Theme.space.s

            Label {
                objectName: "mixer_empty"
                visible: page.mixer.empty !== ""
                text: page.mixer.empty
                color: Theme.colors.text_muted
            }
            AnimatedList {
                objectName: "mixer_rows"
                width: parent.width
                spacing: Theme.space.s
                model: page.mixer.rows
                delegate: MixerRow {
                    width: ListView.view.width
                    mixer: page.mixer
                }
            }
        }
    }
}
