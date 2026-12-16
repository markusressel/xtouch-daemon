// The drawing of the device (the window Device): the bar over it, what the test of the device does while it runs, the
// offer to switch to a device plugged in, and the 8 strips. The strips show what the daemon shows right now; a click
// picks one and its slot, a drag moves its slot, and in Play the mouse is a hand on the device.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Rectangle {
    id: panel
    required property QtObject app
    readonly property QtObject device: app.device
    property alias stage: stage
    property alias bar: bar

    objectName: "devicePanel"
    color: Theme.colors.surface
    implicitHeight: 380

    // the window closes: the preview ends, the test, the virtual device
    readonly property Window window: Window.window
    Connections {
        target: panel.window
        function onVisibleChanged() {
            if (panel.window && !panel.window.visible)
                panel.device.shutdown()
        }
    }
    // the slot picked on a page marks its strip
    Connections {
        target: panel.app.slots
        function onSlotChanged() { panel.device.showSelected(panel.app.slots.slot - 1) }
    }
    Component.onCompleted: device.showSelected(app.slots.slot - 1)

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.space.s
        spacing: Theme.space.xs

        DeviceBar {
            id: bar
            device: panel.device
            Layout.fillWidth: true
        }

        Reveal {
            shown: panel.device.testRunning
            Layout.fillWidth: true
            HelpText {
                objectName: "testHelp"
                width: parent.width
                text: panel.device.testHelp
            }
        }

        BannerReveal {
            shown: panel.device.deviceOffer.shown
            bannerName: "deviceBanner"
            text: panel.device.deviceOffer.text
            Layout.fillWidth: true
            Button {
                objectName: "deviceOfferButton"
                visible: panel.device.deviceOffer.action !== ""
                text: panel.device.deviceOffer.action
                icon.source: "image://icon/swap-horizontal"
                onClicked: panel.device.switchToDevice()
            }
        }

        BannerReveal {
            shown: panel.device.touchOffer.shown
            bannerName: "touchBanner"
            tone: "warn"
            text: panel.device.touchOffer.text
            Layout.fillWidth: true
            Row {
                spacing: Theme.space.xs
                Button {
                    objectName: "touchOfferButton"
                    text: panel.device.touchOffer.action
                    icon.source: "image://icon/hand-back-left-off-outline"
                    property string tip: "Add them to Touchless faders, then save and apply the file: a move counts as a touch"
                    onClicked: panel.device.useWithoutTouch()
                }
                Button {
                    objectName: "touchSettingsButton"
                    text: "Settings"
                    icon.source: "image://icon/cog-outline"
                    property string tip: "Touchless faders on the page Extender"
                    onClicked: panel.device.showTouchSettings()
                }
            }
        }

        BannerReveal {
            shown: panel.device.stuckNotice.shown
            bannerName: "stuckBanner"
            tone: "warn"
            text: panel.device.stuckNotice.text
            Layout.fillWidth: true
            Button {
                objectName: "stuckHideButton"
                text: "Hide"
                icon.source: "image://icon/eye-off-outline"
                property string tip: "Hides this until the touch ends; a fader that sticks later shows it again"
                onClicked: panel.device.hideStuckNotice()
            }
        }

        DrawingStage {
            id: stage
            drawing: panel.device.drawingModel
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: panel.device.drawingModel.minimumHeight
        }

        // what holds each slot, under its strip
        Reveal {
            shown: panel.device.infoShown
            Layout.fillWidth: true
            InfoBar {
                device: panel.device
                drawing: stage.drawing
            }
        }
    }
}
