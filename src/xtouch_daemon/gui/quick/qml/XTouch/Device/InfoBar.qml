// The info bar under the strips: a cell under each strip (as wide as it, at its place) with what holds its slot, the
// timer that runs for it and what the slot shows after. The chip: an icon and a word, with the reasons in its tip. The
// bar under it runs while a timer does: it fills in the warning tone while something arrives, drains in a muted one
// while something leaves, and takes the time that is left (real time, so it is not a `Theme` duration). A click on a
// cell picks its strip. What the cells say is made in Python (`DevicePanel.infoCells`).
import QtQuick
import XTouch
import XTouch.Controls

Item {
    id: bar
    required property QtObject device
    required property QtObject drawing

    objectName: "infoBar"
    // room for all three lines, so the bar doesn't change its height with the timers
    implicitHeight: 3 * lineHeight.height + Theme.size.sliderTrack + 3 * Theme.space.xxs
    FontMetrics {
        id: lineHeight
        font.pointSize: Theme.fontSize.caption
    }

    Repeater {
        model: bar.drawing.stripCount

        Item {
            id: cell
            required property int index
            readonly property var info: bar.device.infoCells[index]
            readonly property point place: bar.drawing.positions[index]
            // what the timer shows while it fades out: the last one that ran
            property var timerInfo: info
            onInfoChanged: if (info.timer) timerInfo = info

            objectName: "infoCell_" + index
            x: bar.drawing.originX + place.x * bar.drawing.panelScale
            width: bar.drawing.stripWidth
            height: bar.height
            opacity: info.shown ? 1 : 0
            Behavior on opacity { ResizeAnimation {} }

            MouseArea {
                objectName: "infoClick_" + cell.index
                anchors.fill: parent
                onClicked: bar.device.pickStrip(cell.index)
            }
            HoverTip {
                text: cell.info.tip
            }

            Column {
                width: parent.width - 2 * Theme.space.xs
                x: Theme.space.xs
                spacing: Theme.space.xxs

                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: Theme.space.xxs
                    Icon {
                        anchors.verticalCenter: parent.verticalCenter
                        size: Theme.iconSize.small
                        name: cell.info.icon
                        color: Theme.colors.text_muted
                    }
                    FadeText {
                        objectName: "infoWord_" + cell.index
                        anchors.verticalCenter: parent.verticalCenter
                        text: cell.info.word
                        font.pointSize: Theme.fontSize.caption
                    }
                }

                Reveal {
                    shown: cell.info.timer
                    width: parent.width
                    Item {
                        id: timer
                        objectName: "infoTimer_" + cell.index
                        readonly property var last: cell.timerInfo
                        // how much of the bar is full: it fills while something arrives, drains while it leaves
                        property real share: 0
                        height: track.height + seconds.height + Theme.space.xxs

                        function run() {
                            animation.stop()
                            share = last.towards ? last.done : 1 - last.done
                            animation.to = last.towards ? 1 : 0
                            animation.duration = Theme.motion ? last.left * 1000 : 0
                            animation.start()
                        }
                        // a new timer starts the bar again; the same one only counts its seconds down
                        readonly property real until: last.until
                        onUntilChanged: if (cell.info.timer) run()
                        Component.onCompleted: if (cell.info.timer) run()
                        NumberAnimation { id: animation; target: timer; property: "share" }

                        Rectangle {
                            id: track
                            width: parent.width
                            height: Theme.size.sliderTrack
                            radius: height / 2
                            color: Theme.tint(Theme.colors.text_muted, Theme.wash.hover)
                            Rectangle {
                                objectName: "infoFill_" + cell.index
                                width: parent.width * timer.share
                                height: parent.height
                                radius: parent.radius
                                color: timer.last.towards ? Theme.colors.tone_warn : Theme.colors.text_muted
                                Behavior on color { ColorFade {} }
                            }
                        }
                        Text {
                            id: seconds
                            objectName: "infoSeconds_" + cell.index
                            anchors.top: track.bottom
                            anchors.topMargin: Theme.space.xxs
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: timer.last.leftText
                            font.pointSize: Theme.fontSize.caption
                            color: Theme.colors.text_muted
                        }
                    }
                }

                FadeText {
                    objectName: "infoThen_" + cell.index
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(implicitWidth, parent.width)
                    elide: Text.ElideRight
                    text: cell.info.then
                    font.pointSize: Theme.fontSize.caption
                    color: Theme.colors.text_muted
                }
            }
        }
    }
}
