// With no slot picked: a line for each slot, what it shows and its problems, with a bar in the color of how it is
// doing; a press picks the slot (as on the cards).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Card {
    id: overview
    required property QtObject slots
    objectName: "overview"

    SectionHeader { text: "Slots"; topPadding: 0 }
    Label {
        width: parent.width
        text: "Pick a slot or a candidate to edit it."
        color: Theme.colors.text_muted
        wrapMode: Text.Wrap
    }
    AnimatedList {
        width: parent.width
        spacing: Theme.space.xs
        model: overview.slots.overview
        delegate: Rectangle {
            id: line
            required property var row
            required property string key
            // the width of the bar at the left edge
            readonly property real barWidth: 3
            objectName: "overview_" + row.slot
            readonly property color hue: Theme.tone(row.tone)
            width: ListView.view.width
            height: body.implicitHeight + 2 * Theme.space.xs
            radius: Theme.radius.small
            color: Theme.tint(hue, mouse.containsMouse ? Theme.wash.hover : Theme.wash.rest)
            Behavior on color { ColorFade {} }
            Behavior on height { ResizeAnimation {} }
            Rectangle {
                width: line.barWidth
                height: parent.height
                radius: 1
                color: line.hue
                Behavior on color { ColorFade {} }
            }
            Column {
                id: body
                x: Theme.space.m
                y: Theme.space.xs
                width: parent.width - Theme.space.m - Theme.space.s
                spacing: Theme.space.xxs
                RowLayout {
                    width: parent.width
                    spacing: Theme.space.s
                    Text {
                        Layout.alignment: Qt.AlignTop
                        text: "Slot " + line.row.slot
                        color: Theme.colors.slot
                        font.pointSize: Theme.fontSize.body
                    }
                    RichFadeText {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop
                        markup: line.row.text
                    }
                }
                // what holds the slot, and the timer that runs for it
                Reveal {
                    width: parent.width
                    shown: line.row.chipText !== "" || line.row.timer.on
                    RowLayout {
                        spacing: Theme.space.s
                        HoldChip {
                            objectName: "overview_chip_" + line.row.slot
                            icon: line.row.chipIcon
                            text: line.row.chipText
                        }
                        HoldBar {
                            objectName: "overview_timer_" + line.row.slot
                            Layout.fillWidth: true
                            timer: line.row.timer
                        }
                    }
                }
            }
            MouseArea {
                id: mouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onPressed: overview.slots.pickSlot(line.row.slot)
            }
            HoverTip { text: line.row.tip }
        }
    }

    // every timer that runs, soonest first
    Reveal {
        objectName: "coming_up"
        width: parent.width
        shown: overview.slots.comingUp.count > 0
        Column {
            spacing: Theme.space.xs
            SectionHeader { text: "Coming up" }
            AnimatedList {
                width: parent.width
                spacing: Theme.space.xs
                model: overview.slots.comingUp
                delegate: Column {
                    id: coming
                    required property var row
                    required property string key
                    objectName: "coming_" + key
                    width: ListView.view.width
                    spacing: Theme.space.xxs
                    FadeText {
                        width: parent.width
                        text: coming.row.text
                        fade: false  // a countdown, changes every second
                        elide: Text.ElideRight
                        font.pointSize: Theme.fontSize.body
                    }
                    HoldBar {
                        width: parent.width
                        timer: coming.row.timer
                    }
                }
            }
        }
    }
}
