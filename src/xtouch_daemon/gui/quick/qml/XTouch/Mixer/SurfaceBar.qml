// The control surface as it shows now, over the mixer while the daemon runs: the LCD of each of its strips with what it
// says, its meter and its number. The mouse on one lights the mixer's strip of the same channel (`hovered`), a click
// brings that strip into view (`picked`).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: bar
    required property QtObject mixer
    signal hovered(string key)
    signal picked(string key)

    objectName: "surface"
    implicitHeight: heading.implicitHeight + Theme.space.s + tiles.implicitHeight

    SectionHeading {
        id: heading
        width: parent.width
        title: "Control surface"
        tip: "The strips of the control surface as they show now: click one to find it below"
    }

    Row {
        id: tiles
        y: heading.implicitHeight + Theme.space.s
        spacing: Theme.space.s

        Repeater {
            model: bar.mixer.surface
            Rectangle {
                id: tile
                required property var modelData
                objectName: "tile_" + modelData.number
                // the tiles fill the column, as the strips under them do
                width: Math.max(Theme.size.mixerTileWidth, (bar.width - (bar.mixer.surface.length - 1) * tiles.spacing) / Math.max(1, bar.mixer.surface.length))
                height: column.implicitHeight + 2 * Theme.space.xs
                radius: Theme.radius.medium
                border.width: 1
                border.color: hover.hovered && modelData.key !== "" ? Theme.colors.accent : Theme.hardware.strip_edge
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
                        implicitHeight: Theme.size.mixerLcdHeight
                        hue: tile.modelData.color
                        lit: tile.modelData.color !== "off"
                        upper: tile.modelData.top
                        lower: tile.modelData.bottom
                        font: bar.mixer.lcdFont
                    }
                    // the meter of the strip lying down, as in the strips below: the clip LED at the right
                    Row {
                        spacing: Theme.size.mixerLedGap
                        Repeater {
                            model: bar.mixer.meterTones
                            Rectangle {
                                required property int index
                                required property string modelData
                                readonly property color hue: Theme.hardware["meter_" + modelData]
                                width: (column.width - (bar.mixer.meterTones.length - 1) * Theme.size.mixerLedGap) / bar.mixer.meterTones.length
                                height: Theme.space.xs
                                radius: 1
                                color: tile.modelData.meter > index ? hue : Qt.tint(Theme.hardware.led_off, Theme.tint(hue, Theme.wash.rest))
                            }
                        }
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: tile.modelData.number
                        font: bar.mixer.printFont
                        color: tile.modelData.muted ? Theme.hardware.mute : Theme.hardware.print_dim
                    }
                }

                HoverHandler {
                    id: hover
                    onHoveredChanged: bar.hovered(hovered ? tile.modelData.key : "")
                }
                TapHandler {
                    enabled: tile.modelData.key !== ""
                    onTapped: bar.picked(tile.modelData.key)
                }
                ToolTip.visible: hover.hovered
                ToolTip.text: tile.modelData.key !== "" ? "Strip " + tile.modelData.number + ": click to find it in the mixer"
                                                       : "Strip " + tile.modelData.number
                ToolTip.delay: Theme.tipDelay
            }
        }
    }
}
