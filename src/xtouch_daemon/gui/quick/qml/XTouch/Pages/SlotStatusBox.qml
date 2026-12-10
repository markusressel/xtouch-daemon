// The box under the path of the inspector: why the slot shows what it shows (`SlotWhySteps`), where its candidate is
// now, and what to do next. It is tinted by how the slot is doing (`info.whyTone`) and gone while it has nothing to
// say (`info.statusVisible`).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Rectangle {
    id: box
    required property QtObject slots
    required property var info
    readonly property color hue: Theme.tone(info.whyTone)
    // the width of the bar at the left edge
    readonly property real barWidth: 3
    objectName: "status_box"

    height: column.implicitHeight + 2 * Theme.space.s
    visible: info.statusVisible
    radius: Theme.radius.small
    color: Theme.tint(hue, Theme.wash.rest)
    Behavior on color { ColorFade {} }
    Behavior on height { ResizeAnimation {} }

    Rectangle {
        width: box.barWidth
        height: parent.height
        radius: 1
        color: box.hue
        Behavior on color { ColorFade {} }
    }

    Column {
        id: column
        x: Theme.space.m
        y: Theme.space.s
        width: parent.width - Theme.space.m - Theme.space.s
        spacing: Theme.space.xs

        Reveal {
            width: parent.width
            shown: box.info.whyLive
            Column {
                width: parent.width
                spacing: Theme.space.xs
                FadeText {
                    objectName: "why_heading"
                    text: box.info.whyHeading
                    color: Theme.colors.text_muted
                }
                RichFadeText {
                    objectName: "why_empty"
                    width: parent.width
                    text: box.info.whyEmpty
                    visible: text !== ""
                }
                SlotWhySteps {
                    objectName: "why_steps"
                    width: parent.width
                    slots: box.slots
                }
                SlotHolds {
                    width: parent.width
                    slots: box.slots
                    info: box.info
                }
            }
        }
        RichFadeText {
            objectName: "channel_text"
            width: parent.width
            markup: box.info.channel
            visible: markup !== ""
        }
        RichFadeText {
            objectName: "hint_text"
            width: parent.width
            markup: box.info.hint
            visible: markup !== ""
        }
    }
}
