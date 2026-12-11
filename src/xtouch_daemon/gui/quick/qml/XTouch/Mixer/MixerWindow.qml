// The window of the mixer (`xtouch-mixer`): the toolbar on top, the control surface as it shows now (while the daemon
// runs), and the strips. The backend (`mixer`) says what they show and does what they change. Compact, the strips are
// narrow and the window small; on top, it stays over the other windows.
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
    minimumWidth: Theme.size.mixerStripCompact * 3
    minimumHeight: Theme.size.mixerFaderMinimum * 3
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

    Shortcut { sequence: "Ctrl+M"; onActivated: window.mixer.setCompact(!window.mixer.compact) }
    Shortcut { sequence: "Ctrl+T"; onActivated: window.mixer.setKeepOnTop(!window.mixer.keepOnTop) }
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
