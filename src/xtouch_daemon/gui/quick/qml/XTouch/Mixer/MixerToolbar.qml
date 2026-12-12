// The bar over the mixer: the sections to show (each with its number of strips), what went wrong last, and the view:
// the zoom (the GUI's), the meters, compact strips, the window on top of the others, the sound cards, and the editor of
// the configuration.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Rectangle {
    id: toolbar
    required property QtObject mixer
    color: Theme.colors.chrome
    implicitHeight: row.implicitHeight + 2 * Theme.space.s

    RowLayout {
        id: row
        // over the column of the strips, so the bar lines up with them in a wide window
        width: Math.min(toolbar.width - 2 * Theme.space.l, Theme.size.mixerContentMaximum)
        x: (toolbar.width - width) / 2
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space.xs

        Repeater {
            model: toolbar.mixer.sections
            ToolButton {
                required property var modelData
                objectName: "section_toggle_" + modelData.value
                visible: modelData.visible
                checkable: true
                checked: modelData.checked
                text: modelData.text
                ToolTip.visible: hovered
                ToolTip.text: modelData.tip
                ToolTip.delay: Theme.tipDelay
                onClicked: toolbar.mixer.toggleSection(modelData.value)
            }
        }

        Label {
            objectName: "status"
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space.s
            text: toolbar.mixer.status
            color: Theme.colors.text_muted
            elide: Text.ElideRight
        }

        ToolButton {
            objectName: "zoom_out"
            text: "−"
            ToolTip.visible: hovered
            ToolTip.text: "Zoom out (Ctrl+−): the GUI zooms with the mixer"
            ToolTip.delay: Theme.tipDelay
            onClicked: toolbar.mixer.zoomBy(-1)
        }
        ToolButton {
            objectName: "zoom"
            text: toolbar.mixer.zoomText
            ToolTip.visible: hovered
            ToolTip.text: "The zoom of the mixer and the GUI: click for 100 % (Ctrl+0)"
            ToolTip.delay: Theme.tipDelay
            onClicked: toolbar.mixer.zoomBy(0)
        }
        ToolButton {
            objectName: "zoom_in"
            text: "+"
            ToolTip.visible: hovered
            ToolTip.text: "Zoom in (Ctrl++): the GUI zooms with the mixer"
            ToolTip.delay: Theme.tipDelay
            onClicked: toolbar.mixer.zoomBy(1)
        }
        IconButton {
            objectName: "meters"
            iconName: "chart-bar"
            checkable: true
            checked: toolbar.mixer.meters
            tip: toolbar.mixer.meters ? "Hide the meters" : "Show the meters"
            onClicked: toolbar.mixer.setMeters(!toolbar.mixer.meters)
        }
        IconButton {
            objectName: "compact"
            iconName: "view-agenda-outline"
            checkable: true
            checked: toolbar.mixer.compact
            tip: toolbar.mixer.compact ? "Full strips (Ctrl+M)" : "Compact strips: low rows, fewer buttons (Ctrl+M)"
            onClicked: toolbar.mixer.setCompact(!toolbar.mixer.compact)
        }
        IconButton {
            objectName: "on_top"
            iconName: toolbar.mixer.keepOnTop ? "pin" : "pin-outline"
            checkable: true
            checked: toolbar.mixer.keepOnTop
            tip: toolbar.mixer.keepOnTop ? "Stays on top of other windows: click to let go (Ctrl+T)" : "Keep on top of other windows (Ctrl+T)"
            onClicked: toolbar.mixer.setKeepOnTop(!toolbar.mixer.keepOnTop)
        }
        IconButton {
            id: cardsButton
            objectName: "cards"
            iconName: "expansion-card-variant"
            tip: "Sound cards and their profiles"
            onClicked: cards.toggle()
            CardsPopover { id: cards; anchor: cardsButton; mixer: toolbar.mixer }
        }
        IconButton {
            objectName: "editor"
            iconName: "cog-outline"
            tip: "Open the editor of the configuration"
            onClicked: toolbar.mixer.openEditor()
        }
    }
}
