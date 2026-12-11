// The fader of a strip, as the motor fader of the device lying down: a cap in a slot with printed marks, loud at the
// right. It glides to a volume set elsewhere, and stays in the hand while dragged. A press on the slot jumps there; a
// double-click asks for 100 % (`unity`), the middle button for Mute (`muteToggled`). The wheel scrolls the mixer; with
// Shift, or turned sideways, it steps the fader (`stepped`). `moved` says each new volume.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: fader
    property int volume: 0
    property int maxVolume: 150
    property bool muted: false
    property string tip: ""

    signal moved(int percent)
    signal stepped(int steps)
    signal unity()
    signal muteToggled()

    readonly property bool dragging: area.dragging
    // the volume the cap shows: the hand's while it holds it
    readonly property real shown: dragging ? area.value : volume
    readonly property real capWidth: Theme.size.mixerCapWidth
    readonly property real travel: Math.max(1, width - capWidth)

    function xOf(percent) { return capWidth / 2 + travel * percent / maxVolume }
    function percentAt(x) { return Math.max(0, Math.min(maxVolume, Math.round((x - capWidth / 2) / travel * maxVolume))) }

    implicitHeight: Theme.size.mixerCapHeight
    implicitWidth: Theme.size.mixerFaderMinimum

    // the printed marks: 0, 50, 100 (longer) and the end
    Repeater {
        model: [0, 50, 100, fader.maxVolume]
        Rectangle {
            required property int modelData
            x: fader.xOf(modelData) - width / 2
            width: 1
            height: modelData === 100 ? fader.height : fader.height / 2
            y: (fader.height - height) / 2
            color: modelData === 100 ? Theme.hardware.print : Theme.hardware.print_dim
        }
    }
    // the slot
    Rectangle {
        x: fader.capWidth / 2 - height / 2
        y: (fader.height - height) / 2
        width: fader.travel + height
        height: Theme.size.mixerSlotWidth
        radius: height / 2
        color: Theme.hardware.slot
    }
    // the cap
    Rectangle {
        id: cap
        objectName: "cap"
        x: fader.xOf(fader.shown) - width / 2
        width: fader.capWidth
        height: fader.height
        radius: Theme.radius.small
        border.width: 1
        border.color: Theme.hardware.cap_line
        opacity: fader.muted ? Theme.disabledOpacity : 1
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Theme.hardware.cap_top }
            GradientStop { position: 1; color: Theme.hardware.cap_bottom }
        }
        // the motor glides; the hand doesn't wait for it
        Behavior on x { enabled: !fader.dragging; NumberAnimation { duration: Theme.resize; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberFade {} }
        Rectangle {
            anchors.centerIn: parent
            width: 2
            height: parent.height - 2 * Theme.space.xs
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
        cursorShape: Qt.SizeHorCursor

        onPressed: mouse => {
            if (mouse.button === Qt.MiddleButton) {
                fader.muteToggled()
                return
            }
            const capX = fader.xOf(fader.volume)
            grip = Math.abs(mouse.x - capX) <= fader.capWidth / 2 ? mouse.x - capX : 0
            value = fader.percentAt(mouse.x - grip)
            dragging = true
            if (value !== fader.volume)
                fader.moved(value)
        }
        onPositionChanged: mouse => {
            if (!dragging)
                return
            const next = fader.percentAt(mouse.x - grip)
            if (next !== value) {
                value = next
                fader.moved(next)
            }
        }
        onReleased: dragging = false
        onCanceled: dragging = false
        onDoubleClicked: mouse => { if (mouse.button === Qt.LeftButton) fader.unity() }
        // the wheel scrolls the strips; sideways or with Shift it steps the fader. A touchpad turns in small parts of a
        // notch: they add up.
        property real turned: 0
        onWheel: wheel => {
            const sideways = wheel.angleDelta.x !== 0 ? wheel.angleDelta.x
                : (wheel.modifiers & Qt.ShiftModifier) ? wheel.angleDelta.y : 0
            if (sideways === 0) {
                wheel.accepted = false
                return
            }
            turned += sideways / 120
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
