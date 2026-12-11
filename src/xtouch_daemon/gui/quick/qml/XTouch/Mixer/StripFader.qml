// The fader of a strip, as the motor fader of the device: a cap in a slot with a printed scale. It glides to a volume
// set elsewhere, and stays in the hand while dragged. A press on the slot jumps there; the wheel steps (`stepped`), a
// double-click asks for 100 % (`unity`), the middle button for Mute (`muteToggled`). `moved` says each new volume.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: fader
    property int volume: 0
    property int maxVolume: 150
    property bool muted: false
    property font face
    // the scale of percent: none on a compact strip
    property bool scaleShown: true
    property string tip: ""

    signal moved(int percent)
    signal stepped(int steps)
    signal unity()
    signal muteToggled()

    readonly property bool dragging: area.dragging
    // the volume the cap shows: the hand's while it holds it
    readonly property real shown: dragging ? area.value : volume
    readonly property real capHeight: Theme.size.mixerCapHeight
    readonly property real travel: Math.max(1, height - capHeight)
    readonly property real slotX: scaleShown ? width - Theme.size.mixerCapWidth / 2 : width / 2

    function yOf(percent) { return capHeight / 2 + travel * (1 - percent / maxVolume) }
    function percentAt(y) { return Math.max(0, Math.min(maxVolume, Math.round((1 - (y - capHeight / 2) / travel) * maxVolume))) }

    implicitWidth: Theme.size.mixerCapWidth + (scaleShown ? Theme.space.l : 0)

    // the printed scale
    Repeater {
        model: fader.scaleShown ? [0, 50, 100, fader.maxVolume] : []
        Item {
            required property int modelData
            width: fader.width
            y: fader.yOf(modelData)
            Rectangle {
                x: fader.slotX - Theme.size.mixerCapWidth / 2
                width: modelData === 100 ? Theme.size.mixerCapWidth : Theme.space.xs
                height: 1
                color: modelData === 100 ? Theme.hardware.print : Theme.hardware.print_dim
            }
            Text {
                anchors.verticalCenter: parent.top
                x: 0
                text: modelData
                font: fader.face
                color: modelData === 100 ? Theme.hardware.print : Theme.hardware.print_dim
            }
        }
    }
    // the slot
    Rectangle {
        x: fader.slotX - width / 2
        y: fader.capHeight / 2 - width / 2
        width: Theme.size.mixerSlotWidth
        height: fader.travel + width
        radius: width / 2
        color: Theme.hardware.slot
    }
    // the cap
    Rectangle {
        id: cap
        objectName: "cap"
        x: fader.slotX - width / 2
        y: fader.yOf(fader.shown) - height / 2
        width: Theme.size.mixerCapWidth
        height: fader.capHeight
        radius: Theme.radius.small
        border.width: 1
        border.color: Theme.hardware.cap_line
        opacity: fader.muted ? Theme.disabledOpacity : 1
        gradient: Gradient {
            GradientStop { position: 0; color: Theme.hardware.cap_top }
            GradientStop { position: 1; color: Theme.hardware.cap_bottom }
        }
        // the motor glides; the hand doesn't wait for it
        Behavior on y { enabled: !fader.dragging; NumberAnimation { duration: Theme.resize; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberFade {} }
        Rectangle {
            anchors.centerIn: parent
            width: parent.width - 2 * Theme.space.xs
            height: 2
            color: Theme.hardware.cap_line
        }
    }

    MouseArea {
        id: area
        objectName: "fader_area"
        property bool dragging: false
        property real value: 0
        // where on the cap the hand took it
        property real grip: 0
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        hoverEnabled: true
        preventStealing: true
        cursorShape: Qt.SizeVerCursor

        onPressed: mouse => {
            if (mouse.button === Qt.MiddleButton) {
                fader.muteToggled()
                return
            }
            const capY = fader.yOf(fader.volume)
            grip = Math.abs(mouse.y - capY) <= fader.capHeight / 2 ? mouse.y - capY : 0
            value = fader.percentAt(mouse.y - grip)
            dragging = true
            if (value !== fader.volume)
                fader.moved(value)
        }
        onPositionChanged: mouse => {
            if (!dragging)
                return
            const next = fader.percentAt(mouse.y - grip)
            if (next !== value) {
                value = next
                fader.moved(next)
            }
        }
        onReleased: dragging = false
        onCanceled: dragging = false
        onDoubleClicked: mouse => { if (mouse.button === Qt.LeftButton) fader.unity() }
        // a touchpad turns in small parts of a notch: they add up
        property real turned: 0
        onWheel: wheel => {
            turned += wheel.angleDelta.y / 120
            const steps = turned > 0 ? Math.floor(turned) : Math.ceil(turned)
            if (steps !== 0) {
                turned -= steps
                fader.stepped(steps)
            }
        }
    }

    ToolTip.visible: (area.containsMouse || area.dragging) && tip !== ""
    ToolTip.text: tip
    ToolTip.delay: area.dragging ? 0 : Theme.tipDelay
}
