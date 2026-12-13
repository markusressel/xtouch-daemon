// A volume (or a balance): a slim track filled in `hue`, toned down, from the notch (or its start) to the value, a slim cap at its
// end (a fader cap seen from the side), small ticks under the track every quarter of 100 %, and a line across the
// track at the notch (100 % of a volume, the middle of a balance). The mouse grabs it anywhere on its height (`volumeHeight`,
// taller than the track). A drag moves the value by how far the mouse moves, so a click alone changes nothing; Shift
// makes a drag finer and skips the snap to the notch. A double-click goes back to the notch. The wheel steps while the
// mouse is on it, Shift in fine steps. With the focus, the arrow keys step, Page Up and Page Down step further, Home
// and End go to the scale's `home` and `end`. A tooltip shows the value as the scale writes it (a volume in percent
// and decibels, a custom channel's value in its own units) while the mouse is on it or drags it. Disabled, it shows the track alone and takes no input
// (a tooltip of why is the user's). `scale` (`gui/quick/volume.py`) decides the numbers; `moved(percent)` says a value
// the user chose. A change from outside follows quickly (`Theme.follow`); a drag doesn't.
//
// A bar may show more than it takes (`scale.shownMinimum` to `shownMaximum`): the bars of a group share it, so 100 %
// stands at one place in all of them. There the track is thin. A line across the track marks the notch, and the fill
// above 100 % (the sound amplified) is brighter. A new scale glides in (`Theme.resize`), but not during a drag: the
// bar keeps its scale until the drag ends, so it doesn't move under the mouse.
import QtQuick
import QtQuick.Controls
import XTouch

Item {
    id: bar
    required property QtObject scale
    property real value: 0
    property color hue: Theme.colors.accent
    property bool muted: false
    // not in use (nothing plays, a choice not chosen): the fill nearly the track's grey, it still works
    property bool inactive: false
    // the outline of a fill too pale for the surface (`Theme.lcdEdge`); transparent: none
    property color edge: "transparent"
    readonly property bool dragging: mouse.dragging
    // the scale in use: the bar's, except during a drag, which keeps the one it started with
    property QtObject used: scale
    Binding on used { when: !mouse.dragging; value: bar.scale; restoreMode: Binding.RestoreNone }
    // what the whole width shows, gliding to a new scale
    property real low: used.shownMinimum
    property real high: used.shownMaximum
    Behavior on low { NumberAnimation { duration: Theme.resize; easing.type: Easing.OutCubic } }
    Behavior on high { NumberAnimation { duration: Theme.resize; easing.type: Easing.OutCubic } }
    readonly property bool hovered: mouse.containsMouse
    signal moved(int percent)

    // what the bar shows: the volume, or where the drag is
    property real shown: mouse.dragging ? mouse.dragValue : value
    // follows the live value quickly (a fader of the control surface sends many updates a second): it arrives before
    // the next one, so it never lags behind; never while the user drags
    Behavior on shown {
        enabled: !mouse.dragging
        NumberAnimation { duration: Theme.follow; easing.type: Easing.OutCubic }
    }

    readonly property real span: track.width
    function at(percent) {
        return track.x + track.width * Math.max(0, Math.min(1, (percent - bar.low) / Math.max(1, bar.high - bar.low)))
    }
    function choose(percent) {
        if (percent !== Math.round(bar.value))
            bar.moved(percent)
    }

    implicitWidth: Theme.size.mixerDetailsField
    implicitHeight: Theme.size.volumeHeight
    activeFocusOnTab: enabled
    opacity: enabled ? 1 : Theme.disabledOpacity
    Accessible.role: Accessible.Slider
    Accessible.name: bar.scale.text(bar.value)

    // the whole width: thin, where the bar shows more than it takes
    Rectangle {
        id: track
        x: Theme.size.volumeCapWidth / 2
        width: parent.width - Theme.size.volumeCapWidth
        anchors.verticalCenter: parent.verticalCenter
        height: Theme.size.volumeTrackOutside
        color: Theme.tint(Theme.colors.text, Theme.layer.press)
    }
    // what it takes, from its minimum to its maximum
    Rectangle {
        objectName: "range"
        x: bar.at(bar.used.minimum)
        width: bar.at(bar.used.maximum) - x
        anchors.verticalCenter: parent.verticalCenter
        height: Theme.size.volumeTrack
        radius: height / 2
        color: Theme.tint(Theme.colors.text, bar.hovered && bar.enabled ? Theme.wash.hover : Theme.layer.press)
        Behavior on color { ColorFade {} }
    }
    Rectangle {
        objectName: "fill"
        // from the notch, or from the start where the notch is at it
        readonly property real origin: bar.at(Math.max(bar.used.minimum, Math.min(bar.used.unity, 0)))
        x: Math.min(origin, bar.at(bar.shown))
        width: Math.abs(bar.at(bar.shown) - origin)
        anchors.verticalCenter: parent.verticalCenter
        height: Theme.size.volumeTrack
        radius: height / 2
        // the hue toned down over the track (a list of bars stays calm), softer still while muted or not in use;
        // disabled, the track alone
        visible: bar.enabled
        color: Theme.tint(bar.hue, bar.muted ? Theme.wash.fillMuted : bar.inactive ? Theme.wash.fillInactive : Theme.wash.fill)
        border.width: bar.edge.a > 0 ? Theme.size.paleEdge : 0
        border.color: bar.edge
        Behavior on color { ColorFade {} }
        // above 100 %, the sound amplified: brighter (a fill that starts at the notch, a balance, has none)
        Rectangle {
            objectName: "fillAbove"
            readonly property real from: bar.at(bar.used.unity)
            visible: parent.origin < from && bar.at(bar.shown) > from && !bar.muted && !bar.inactive
            x: from - parent.x
            width: bar.at(bar.shown) - from
            height: parent.height
            radius: parent.radius
            color: Theme.tint(bar.hue, Theme.wash.fillAbove)
        }
    }
    // the line across the track at the notch: in a group, the notches stand in one column
    Rectangle {
        objectName: "unity"
        x: bar.at(bar.used.unity) - width / 2
        anchors.verticalCenter: parent.verticalCenter
        width: Theme.size.volumeTickWidth
        height: Theme.size.volumeUnity
        color: Theme.colors.text_muted
    }
    // the ticks under the track; the line above marks the notch
    Repeater {
        model: bar.used.ticks
        Rectangle {
            required property int modelData
            readonly property bool notch: modelData === bar.used.unity
            objectName: "tick"
            visible: !notch
            x: bar.at(modelData) - width / 2
            y: track.y + track.height + Theme.space.xxs
            width: Theme.size.volumeTickWidth
            height: notch ? Theme.size.volumeNotch : Theme.size.volumeTick
            color: notch ? Theme.colors.text_muted : Theme.tint(Theme.colors.text_muted, Theme.wash.outline)
        }
    }
    Rectangle {
        id: cap
        objectName: "cap"
        visible: bar.enabled
        x: bar.at(bar.shown) - width / 2
        anchors.verticalCenter: parent.verticalCenter
        width: Theme.size.volumeCapWidth
        height: bar.hovered || bar.dragging || bar.activeFocus ? Theme.size.volumeCapHover : Theme.size.volumeCapHeight
        radius: width / 2
        color: Theme.colors.text
        Behavior on height { NumberFade {} }
        // the keyboard focus
        Rectangle {
            anchors.centerIn: parent
            width: parent.width + 2 * (Theme.focusWidth + Theme.space.xxs)
            height: parent.height + 2 * (Theme.focusWidth + Theme.space.xxs)
            radius: width / 2
            color: "transparent"
            border.width: Theme.focusWidth
            border.color: Theme.colors.focus
            visible: bar.activeFocus
        }
    }

    MouseArea {
        id: mouse
        property bool dragging: false
        property real dragValue: 0
        property real startX: 0
        property real startValue: 0
        // the wheel's turn not yet a whole step (touchpads turn in fractions)
        property real turned: 0

        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        preventStealing: true
        onPressed: event => {
            bar.forceActiveFocus(Qt.MouseFocusReason)
            startX = event.x
            startValue = bar.value
            dragValue = bar.value
        }
        onPositionChanged: event => {
            if (!pressed)
                return
            if (!dragging && Math.abs(event.x - startX) < Application.styleHints.startDragDistance)
                return
            dragging = true
            const percent = bar.used.dragged(startValue, event.x - startX, bar.span, (event.modifiers & Qt.ShiftModifier) !== 0)
            if (percent !== Math.round(dragValue)) {
                dragValue = percent
                bar.moved(percent)
            }
        }
        onReleased: dragging = false
        onCanceled: dragging = false
        onDoubleClicked: bar.choose(Math.max(bar.scale.minimum, Math.min(bar.scale.maximum, bar.scale.unity)))
        onWheel: event => {
            const delta = event.angleDelta.y !== 0 ? event.angleDelta.y : -event.angleDelta.x
            turned += delta / 120
            const steps = turned > 0 ? Math.floor(turned) : Math.ceil(turned)
            if (steps !== 0) {
                turned -= steps
                bar.choose(bar.scale.stepped(bar.value, steps, (event.modifiers & Qt.ShiftModifier) ? "fine" : "step"))
            }
        }
    }

    Keys.onPressed: event => {
        const size = (event.modifiers & Qt.ShiftModifier) ? "fine" : "step"
        switch (event.key) {
        case Qt.Key_Right: case Qt.Key_Up: bar.choose(bar.scale.stepped(bar.value, 1, size)); break
        case Qt.Key_Left: case Qt.Key_Down: bar.choose(bar.scale.stepped(bar.value, -1, size)); break
        case Qt.Key_PageUp: bar.choose(bar.scale.stepped(bar.value, 1, "page")); break
        case Qt.Key_PageDown: bar.choose(bar.scale.stepped(bar.value, -1, "page")); break
        case Qt.Key_Home: bar.choose(bar.scale.home); break
        case Qt.Key_End: bar.choose(bar.scale.end); break
        default: return
        }
        event.accepted = true
    }

    ToolTip.visible: bar.hovered || bar.dragging
    ToolTip.text: bar.scale.text(bar.shown)
    ToolTip.delay: bar.dragging ? 0 : Theme.tipDelay
}
