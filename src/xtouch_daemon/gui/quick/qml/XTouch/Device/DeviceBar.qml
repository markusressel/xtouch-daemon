// The bar over the drawing: Select and Play and what they do, over the middle of the drawing the mode the device
// shows, and on the right whether the drawing is live, the hosted virtual device, sleep and the test of the device. The
// mode pill stays centered unless the ends need room: the left end (the hint of Select and Play, and what the mouse
// plays on) is cut rather than make the window wider.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Item {
    id: bar
    required property QtObject device

    // The rule for the mode pill: it is centered, but never nearer to the buttons at the left or to the pills at the
    // right than `Theme.space.s`. The left end takes what the pill leaves it. Nothing here depends on the left end,
    // so the bindings run one way: the right pills, the mode pill, then the left end.
    readonly property real modeMinX: segments.width + Theme.space.s
    readonly property real modeMaxX: right.x - Theme.space.s - modePill.width
    readonly property real modeX: Math.max(Math.min((width - modePill.width) / 2, modeMaxX), modeMinX)
    readonly property real leftLimit: (device.modeStatus.shown ? modeX : right.x) - Theme.space.s

    implicitHeight: Theme.controlHeight
    objectName: "deviceBar"

    DetailsPopover { id: livePopover; objectName: "livePopover"; details: bar.device.liveDetails; anchor: livePill }
    DetailsPopover { id: modesPopover; objectName: "modesPopover"; details: bar.device.modesDetails; anchor: modePill }
    DetailsPopover {
        id: virtualPopover; objectName: "virtualPopover"; details: bar.device.virtualDetails; anchor: virtualPill
    }

    // what is at the left: Select and Play (their segments keep the keys for the strips: no focus), the hint and
    // what the mouse plays on; the hint shrinks (and is elided) when the width is short
    RowLayout {
        id: leftBox
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(0, bar.leftLimit)
        spacing: Theme.space.s

        SegmentGroup {
            id: segments
            objectName: "hands"
            SegmentButton {
                objectName: "modeSelect"
                text: "Select"
                iconName: "cursor-default-outline"
                checked: !bar.device.playing
                focusPolicy: Qt.NoFocus
                onClicked: bar.device.setPlaying(false)
                HoverTip { text: bar.device.selectTip }
            }
            SegmentButton {
                objectName: "modePlay"
                text: "Play"
                iconName: "hand-back-right-outline"
                checked: bar.device.playing
                enabled: bar.device.playEnabled
                focusPolicy: Qt.NoFocus
                onClicked: bar.device.setPlaying(true)
                HoverTip { text: bar.device.playTip }
            }
        }

        Label {
            objectName: "modeHint"
            Layout.fillWidth: true
            Layout.maximumWidth: implicitWidth
            elide: Text.ElideRight
            text: bar.device.modeHint
            color: Theme.colors.text_muted
            font.pointSize: Theme.fontSize.caption
            HoverTip { text: bar.device.modeHintTip }
        }

        Pill {
            objectName: "handPill"
            visible: bar.device.handStatus.shown
            text: bar.device.handStatus.text
            tone: bar.device.handStatus.tone
            Layout.minimumWidth: implicitWidth
            HoverTip { text: bar.device.handStatus.tip }
        }
        // takes the room the others leave: without it, the layout spreads the hint and the pill apart
        Item { Layout.fillWidth: true }
    }

    Pill {
        id: modePill
        objectName: "modePill"
        visible: bar.device.modeStatus.shown
        text: bar.device.modeStatus.text
        tone: bar.device.modeStatus.tone
        clickable: true
        anchors.verticalCenter: parent.verticalCenter
        x: bar.modeX
        Behavior on x { ResizeAnimation {} }
        onClicked: modesPopover.toggle()
        HoverTip { text: bar.device.modeStatus.tip }
    }

    Row {
        id: right
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space.xs
        Pill {
            id: livePill
            objectName: "livePill"
            anchors.verticalCenter: parent.verticalCenter
            text: bar.device.liveStatus.text
            tone: bar.device.liveStatus.tone
            clickable: true
            onClicked: livePopover.toggle()
            HoverTip { text: bar.device.liveStatus.tip }
        }
        Pill {
            id: virtualPill
            objectName: "virtualPill"
            anchors.verticalCenter: parent.verticalCenter
            visible: bar.device.virtualStatus.shown
            text: bar.device.virtualStatus.text
            tone: bar.device.virtualStatus.tone
            clickable: true
            onClicked: virtualPopover.toggle()
        }
        Item { width: Theme.space.xs; height: 1 }
        Button {
            objectName: "sleepButton"
            text: "Sleep"
            icon.source: "image://icon/sleep"
            checked: bar.device.sleepOn
            visible: bar.device.sleepVisible
            focusPolicy: Qt.NoFocus
            onClicked: bar.device.toggleSleep(!bar.device.sleepOn)
            HoverTip { text: bar.device.sleepTip }
        }
        Button {
            objectName: "testButton"
            text: "Test the device"
            icon.source: "image://icon/test-tube"
            checked: bar.device.testRunning
            visible: bar.device.testVisible
            enabled: bar.device.testEnabled
            focusPolicy: Qt.NoFocus
            onClicked: bar.device.toggleTest(!bar.device.testRunning)
            HoverTip { text: bar.device.testTip }
        }
        Button {
            objectName: "tryButton"
            text: "Try without a device"
            icon.source: "image://icon/play-circle-outline"
            visible: bar.device.tryVisible
            onClicked: bar.device.tryWithoutDevice()
            HoverTip { text: bar.device.tryTip }
        }
        Button {
            objectName: "useVirtualButton"
            text: "Use the virtual device"
            icon.source: "image://icon/monitor-shimmer"
            visible: bar.device.useVirtualVisible
            onClicked: bar.device.useVirtualDevice()
            HoverTip { text: bar.device.useVirtualTip }
        }
    }
}
