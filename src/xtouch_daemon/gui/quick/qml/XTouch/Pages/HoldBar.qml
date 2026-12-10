// A thin bar of a timer that runs (`timer`: a map of `pages/slots_holds.py`), and the seconds left. It fills in a warning
// tone while the timer brings something (`towards`) and drains, muted, while it ends something. It animates from its
// share now to the end over the time left (real time, not a `Theme` duration), and starts anew only for another timer
// (`run`). A timer that ends fades out with its last values: the bar never jumps.
import QtQuick
import XTouch
import XTouch.Controls

Item {
    id: bar
    required property var timer
    // the timer as long as it ran: what the bar shows while it fades out
    property var last: timer
    // the height of the bar
    readonly property real thickness: 3
    // the share of the time that passed
    property real passed: 0

    implicitHeight: reveal.implicitHeight

    function retain() {
        if (!timer.on) return
        last = timer
        run.stop()
        passed = timer.done
        if (timer.left > 0) {
            run.duration = timer.left * 1000
            run.start()
        } else {
            passed = 1
        }
    }
    onTimerChanged: {
        // the seconds left show anew every second; the bar restarts for another timer only
        if (!timer.on) return
        if (timer.run !== last.run || !run.running) retain()
        else last = timer
    }
    Component.onCompleted: retain()

    NumberAnimation { id: run; target: bar; property: "passed"; to: 1 }

    Reveal {
        id: reveal
        width: bar.width
        shown: bar.timer.on
        Row {
            spacing: Theme.space.s
            height: Math.max(label.implicitHeight, bar.thickness)
            Item {
                objectName: "hold_bar"
                width: bar.width - label.width - Theme.space.s
                height: parent.height
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width
                    height: bar.thickness
                    radius: bar.thickness / 2
                    color: Theme.tint(fill.color, Theme.wash.rest)
                    Rectangle {
                        id: fill
                        width: parent.width * (bar.last.towards ? bar.passed : 1 - bar.passed)
                        height: parent.height
                        radius: parent.radius
                        color: bar.last.towards ? Theme.colors.tone_warn : Theme.colors.text_muted
                        Behavior on color { ColorFade {} }
                    }
                }
            }
            FadeText {
                id: label
                objectName: "hold_left"
                anchors.verticalCenter: parent.verticalCenter
                text: bar.last.text
                fade: false  // a countdown, changes every second
                color: Theme.colors.text_muted
                font.pointSize: Theme.fontSize.caption
            }
        }
    }
}
