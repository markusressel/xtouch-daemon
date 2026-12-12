// The control surface as it shows now, over the mixer while the daemon runs: the LCD of each of its strips with what it
// says, its meter and its number, small, 8 in a line (4 in two lines in a narrow window). The mouse on one lights the mixer's strip of the same channel (`hovered`), a click
// brings that strip into view (`picked`).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: bar
    required property QtObject mixer
    // only the heading: in a narrow window until it is opened
    property bool folded: false
    signal hovered(string key)
    signal picked(string key)

    objectName: "surface"
    implicitHeight: Math.max(heading.implicitHeight, fold.implicitHeight) + (folded ? 0 : Theme.space.s + tiles.implicitHeight)

    SectionHeading {
        id: heading
        width: parent.width
        title: "Control surface"
        tip: "The strips of the control surface as they show now: click one to find it below"
        anchors.verticalCenter: fold.verticalCenter
    }
    IconButton {
        id: fold
        objectName: "surface_fold"
        anchors.right: parent.right
        iconName: bar.folded ? "chevron-down" : "chevron-up"
        tip: bar.folded ? "Show the strips of the control surface" : "Hide the strips of the control surface"
        onClicked: bar.folded = !bar.folded
    }

    Grid {
        id: tiles
        visible: !bar.folded
        y: fold.height + Theme.space.s
        spacing: Theme.space.s
        // 8 small tiles in a line where they fit, else 2 lines of 4
        columns: bar.width >= repeater.count * (Theme.size.mixerTileWidth + spacing) ? repeater.count : Math.ceil(repeater.count / 2)

        Repeater {
            id: repeater
            // tiles are kept while what they show changes: the mouse on one stays
            model: bar.mixer.surface
            Rectangle {
                id: tile
                required property var row
                objectName: "tile_" + row.number
                // the tiles fill the column, as the rows under them do
                width: (bar.width - (tiles.columns - 1) * tiles.spacing) / Math.max(1, tiles.columns)
                height: column.implicitHeight + 2 * Theme.space.xs
                radius: Theme.radius.medium
                border.width: 1
                border.color: hover.hovered && row.key !== "" ? Theme.colors.accent : Theme.hardware.strip_edge
                Behavior on border.color { ColorFade {} }
                gradient: Gradient {
                    GradientStop { position: 0; color: Theme.hardware.strip_top }
                    GradientStop { position: 1; color: Theme.hardware.strip_bottom }
                }

                Column {
                    id: column
                    x: Theme.space.xs
                    y: Theme.space.xs
                    width: parent.width - 2 * Theme.space.xs
                    spacing: Theme.space.xxs
                    StripLcd {
                        width: parent.width
                        hue: tile.row.color
                        lit: tile.row.color !== "off"
                        upper: tile.row.top
                        lower: tile.row.bottom
                        font: bar.mixer.lcdFont
                    }
                    // the meter of the strip, lying down to save room: the clip LED at the right
                    Row {
                        spacing: Theme.size.mixerLedGap
                        Repeater {
                            model: bar.mixer.meterTones
                            Rectangle {
                                required property int index
                                required property string modelData
                                readonly property color hue: Theme.hardware["meter_" + modelData]
                                width: (column.width - (bar.mixer.meterTones.length - 1) * Theme.size.mixerLedGap) / bar.mixer.meterTones.length
                                height: Theme.size.mixerLedHeight
                                radius: 1
                                color: tile.row.meter > index ? hue : Qt.tint(Theme.hardware.slot, Theme.tint(hue, Theme.wash.hover))
                            }
                        }
                    }
                    Label {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: tile.row.number
                        font.pointSize: Theme.fontSize.caption
                        color: tile.row.muted ? Theme.hardware.mute : Theme.hardware.print_dim
                    }
                }

                HoverHandler {
                    id: hover
                    onHoveredChanged: bar.hovered(hovered ? tile.row.key : "")
                }
                TapHandler {
                    enabled: tile.row.key !== ""
                    onTapped: bar.picked(tile.row.key)
                }
                ToolTip.visible: hover.hovered
                ToolTip.text: tile.row.key !== "" ? "Strip " + tile.row.number + ": click to find it in the mixer"
                                                       : "Strip " + tile.row.number
                ToolTip.delay: Theme.tipDelay
            }
        }
    }
}
