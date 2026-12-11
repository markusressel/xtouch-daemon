// The window of the mixer (`xtouch-mixer`): the toolbar on top, the control surface as it shows now (while the daemon
// runs), and the strips as rows. The backend (`mixer`) says what they show and does what they change. Compact, the
// strips are low and the window small; on top, it stays over the other windows. Its zoom is the GUI's.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

ApplicationWindow {
    id: window
    required property QtObject mixer
    readonly property var startSize: mixer.windowSize(mixer.compact)

    objectName: "mixer_window"
    title: "X-Touch Extender Mixer"
    width: Math.min(startSize[0], Screen.desktopAvailableWidth)
    height: Math.min(startSize[1], Screen.desktopAvailableHeight)
    minimumWidth: Theme.size.mixerLcdCompactWidth + Theme.size.mixerFaderMinimum + Theme.size.mixerKeysWidth
    minimumHeight: Theme.size.mixerLcdHeight * 6
    visible: true
    flags: mixer.keepOnTop ? (Qt.Window | Qt.WindowStaysOnTopHint) : Qt.Window

    header: MixerToolbar { mixer: window.mixer }

    // each layout keeps its own size: the compact window stays small, the full one big
    Connections {
        target: window.mixer
        function onViewChanged() {
            const size = window.mixer.windowSize(window.mixer.compact)
            if (size[0] !== window.width || size[1] !== window.height) {
                window.width = Math.min(size[0], Screen.desktopAvailableWidth)
                window.height = Math.min(size[1], Screen.desktopAvailableHeight)
            }
        }
    }
    onWidthChanged: keep.restart()
    onHeightChanged: keep.restart()
    Timer {
        id: keep
        interval: Theme.tipDelay
        onTriggered: window.mixer.keepSize(window.mixer.compact, window.width, window.height)
    }

    // a new zoom starts the window again (Qt scales an application only when it starts)
    Connections {
        target: window.mixer
        function onRestart() { window.close() }
    }

    Shortcut { sequences: ["Ctrl+M"]; onActivated: window.mixer.setCompact(!window.mixer.compact) }
    Shortcut { sequences: ["Ctrl+T"]; onActivated: window.mixer.setKeepOnTop(!window.mixer.keepOnTop) }
    // as in the GUI: the zoom is the same for both
    Shortcut { sequences: [StandardKey.ZoomIn, "Ctrl+="]; onActivated: window.mixer.zoomBy(1) }
    Shortcut { sequences: [StandardKey.ZoomOut]; onActivated: window.mixer.zoomBy(-1) }
    Shortcut { sequences: ["Ctrl+0"]; onActivated: window.mixer.zoomBy(0) }
    Shortcut { sequences: [StandardKey.Quit]; onActivated: window.close() }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Flickable {
            objectName: "surface_bar"
            visible: window.mixer.daemonRuns && !window.mixer.compact
            Layout.fillWidth: true
            Layout.topMargin: Theme.space.s
            implicitHeight: surface.implicitHeight
            contentWidth: surface.implicitWidth + 2 * Theme.space.s
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            SurfaceBar {
                id: surface
                x: Theme.space.s
                mixer: window.mixer
                onHovered: key => bank.highlightedKey = key
                onPicked: key => bank.show(key)
            }
        }

        StripBank {
            id: bank
            mixer: window.mixer
            compact: window.mixer.compact
            dragLayer: window.contentItem
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: Theme.space.s
        }
    }
}
