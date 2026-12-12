// The badge of a held row (its sound went, the row stays a while): why and how long ("Paused · 4:12"), on a pill
// whose fill in the row's color drains until the row goes. It drains over the time left (real time, not a `Theme`
// duration) and starts anew when the time does (a touch on the row). Its tooltip says what the row still does. The
// backend (`mixer.holdTimer`) gives the share, the time and the texts.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Rectangle {
    id: badge
    required property QtObject mixer
    required property string key
    required property var row
    property color hue: Theme.colors.accent
    // the share of the time left, the texts, and the end of the time it drains to
    property real share: 0
    property string text: ""
    property string tip: ""
    property real until: 0

    objectName: "hold_badge"
    visible: row.held
    implicitWidth: label.implicitWidth + 2 * Theme.space.s
    implicitHeight: label.implicitHeight + 2 * Theme.space.xxs
    radius: height / 2
    color: Theme.tint(Theme.colors.text, Theme.layer.press)
    clip: true

    function restart() {
        drain.stop()
        until = row.holdUntil
        if (!row.held) return
        const timer = mixer.holdTimer(key)
        share = timer.share
        text = timer.text
        tip = timer.tip
        drain.duration = timer.ms
        drain.start()
    }
    onRowChanged: if (row.holdUntil !== until) restart()
    Component.onCompleted: restart()
    NumberAnimation { id: drain; target: badge; property: "share"; to: 0 }
    Timer {
        // the time in the text, every second
        interval: 1000
        repeat: true
        running: badge.row.held
        onTriggered: {
            const timer = badge.mixer.holdTimer(badge.key)
            badge.text = timer.text
            badge.tip = timer.tip
        }
    }

    Rectangle {
        objectName: "hold_fill"
        width: parent.width * badge.share
        height: parent.height
        radius: parent.radius
        color: Theme.tint(badge.hue, Theme.wash.press)
    }
    Label {
        id: label
        anchors.centerIn: parent
        text: badge.text
        font.pointSize: Theme.fontSize.caption
        color: Theme.colors.text
    }
    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered && badge.tip !== ""
    ToolTip.text: badge.tip
    ToolTip.delay: Theme.tipDelay
}
