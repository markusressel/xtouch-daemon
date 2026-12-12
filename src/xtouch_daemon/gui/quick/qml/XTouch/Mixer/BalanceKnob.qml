// The encoder of a strip with its ring of LEDs, as on the device, for the balance: the ring lights from the middle to
// the side the sound leans to. Dragging sideways or the wheel turns it (`turned`, in steps), a double-click centers it
// (`centered`). Without a balance (a mono stream) it is dark and does nothing.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: knob
    property real balance: 0
    property string tip: ""
    readonly property int leds: 11
    readonly property int middle: (leds - 1) / 2
    // the LED the balance points at
    readonly property int at: Math.round(middle + balance * middle)

    signal turned(int steps)
    signal centered()

    implicitWidth: Theme.size.mixerKnob
    implicitHeight: Theme.size.mixerKnob
    opacity: enabled ? 1 : Theme.disabledOpacity

    Repeater {
        model: knob.leds
        Rectangle {
            required property int index
            // from the lower left (-135°) over the top to the lower right (135°)
            readonly property real angle: (-135 + 270 * index / (knob.leds - 1)) * Math.PI / 180
            readonly property bool lit: knob.enabled
                && (index === knob.middle || (index >= Math.min(knob.at, knob.middle) && index <= Math.max(knob.at, knob.middle)))
            width: Theme.size.mixerRingLed
            height: Theme.size.mixerRingLed
            radius: width / 2
            x: knob.width / 2 + Math.sin(angle) * (knob.width / 2 - width) - width / 2
            y: knob.height / 2 - Math.cos(angle) * (knob.height / 2 - height) - height / 2
            color: lit ? Theme.hardware.ring : Qt.tint(Theme.hardware.led_off, Theme.tint(Theme.hardware.ring, Theme.wash.hover))
        }
    }
    Rectangle {
        anchors.centerIn: parent
        width: knob.width - 2 * Theme.size.mixerRingLed - 2 * Theme.space.s
        height: width
        radius: width / 2
        border.width: 1
        border.color: Theme.hardware.collar_outer
        gradient: Gradient {
            GradientStop { position: 0; color: Theme.hardware.knob_top }
            GradientStop { position: 1; color: Theme.hardware.knob_bottom }
        }
        // where it points
        Rectangle {
            width: 2
            height: parent.height / 2 - Theme.space.xxs
            x: parent.width / 2 - 1
            y: Theme.space.xxs
            color: Theme.hardware.print
            transformOrigin: Item.Bottom
            rotation: knob.balance * 135
            Behavior on rotation { NumberAnimation { duration: Theme.fade } }
        }
    }

    MouseArea {
        id: area
        property real lastX: 0
        property real turnedRest: 0
        anchors.fill: parent
        enabled: knob.enabled
        hoverEnabled: true
        cursorShape: Qt.SizeHorCursor
        onPressed: mouse => lastX = mouse.x
        onPositionChanged: mouse => {
            if (!pressed)
                return
            const steps = Math.trunc((mouse.x - lastX) / Theme.space.s)
            if (steps !== 0) {
                lastX += steps * Theme.space.s
                knob.turned(steps)
            }
        }
        onDoubleClicked: knob.centered()
        onWheel: wheel => {
            turnedRest += wheel.angleDelta.y / 120
            const steps = turnedRest > 0 ? Math.floor(turnedRest) : Math.ceil(turnedRest)
            if (steps !== 0) {
                turnedRest -= steps
                knob.turned(steps)
            }
        }
    }

    ToolTip.visible: area.containsMouse && tip !== ""
    ToolTip.text: tip
    ToolTip.delay: Theme.tipDelay
}
