// A row of the mixer: the color of the channel that takes it (the LCD of its strip, as a bar), its icon, name and
// subtitle, its volume bar with the meter of the device beside it (8 LEDs stacked), the volume in percent and dB, Mute,
// Default, the dropdown of where it plays to (or the choices of a channel), the tag of the strip of the control surface
// that shows it, and a button that opens its details. In a narrow window the volume takes a second line and the
// dropdown goes into the details; a compact narrow row stays one line without the percent. The row (`row`) is complete; the backend (`mixer`) does the changes. A stream or recording is
// dragged by its name onto an output or input.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Item {
    id: line
    required property string key
    required property var row
    required property QtObject mixer
    property bool narrow: false
    property bool compact: false
    // where a dragged name is drawn, over every row
    property Item dragLayer: null
    // the list: it hears where the mouse rests, and says which row the others relate to (`focusKey`, `focusLinks`)
    property Item host: null

    readonly property int level: mixer.levels[key] !== undefined ? mixer.levels[key] : 0
    readonly property bool wide: width >= Theme.size.mixerWide
    readonly property bool twoLines: narrow && !compact
    // the color of the channel that takes it; grey for a row no channel holds (in the tree), the accent without one
    readonly property color hue: row.color === "" ? Theme.colors.text_muted
        : Theme.lcd[row.color] !== undefined && row.color !== "off" ? Theme.lcd[row.color] : Theme.colors.accent
    // the outline of a color too pale for the surface (white on the light theme), transparent for none
    readonly property color edge: Theme.lcdEdge[row.color] !== undefined && row.color !== "off" ? Theme.lcdEdge[row.color] : "transparent"
    // in use, ready but not in use, or out of reach (`row.look`): the name, the color bar and the fill say it
    readonly property string look: row.look
    // the mouse on the color bar or the tag: the rows that belong with this one stay, the others dim
    readonly property bool pointed: accentHover.hovered || tagHover.hovered
    onPointedChanged: if (host) host.hover(key, row.links, pointed)
    // under a channel (the tree): it stands in, with a line from the channel
    readonly property bool child: row.tree === "child" || row.tree === "last"
    readonly property real indent: child ? Theme.size.mixerIndent : 0
    // the mouse rests on another row: this one is related to it (tinted) or not (dim)
    readonly property string relation: host === null || host.focusKey === "" || host.focusKey === key ? ""
        : host.focusLinks.indexOf(key) >= 0 ? "related" : "dim"
    // a drag of the name or of the volume: no row dims meanwhile
    readonly property bool busy: drag.active || volumeBar.dragging
    onBusyChanged: if (host) host.setBusy(busy)
    Component.onDestruction: if (host) { host.hover(key, [], false); if (busy) host.setBusy(false) }

    objectName: "strip_" + key
    implicitHeight: main.height + details.height
    opacity: relation === "dim" ? Theme.focusDim : 1
    Behavior on opacity { NumberFade {} }

    // the mouse on it, or a stream dragged onto it
    Rectangle {
        anchors.fill: parent
        radius: Theme.radius.medium
        // no highlight under the mouse: it flickered across the list; the controls show their own hover
        color: dropArea.containsDrag ? Theme.colors.accent_tint
            : line.relation === "related" ? Theme.tint(line.hue, Theme.wash.rest) : "transparent"
        Behavior on color { ColorFade {} }
    }
    Rectangle {
        anchors.bottom: parent.bottom
        x: line.indent
        width: parent.width - line.indent
        height: 1
        color: Theme.colors.border
    }

    // the tree: a line from the bar of a channel down along the rows under it, with an elbow to each of them
    TreeLines {
        anchors.fill: parent
        tree: line.row.tree
        stem: Theme.space.s + Theme.size.mixerAccentWidth / 2
        indent: line.indent
        from: accent.y + accent.height + grid.anchors.topMargin
        middle: main.height / 2
    }

    Item {
        id: main
        width: parent.width
        height: line.compact ? Theme.size.mixerRowCompact : line.twoLines ? Theme.size.mixerRowTwoLines : Theme.size.mixerRowHeight

        GridLayout {
            id: grid
            anchors.fill: parent
            anchors.leftMargin: Theme.space.s + line.indent
            anchors.rightMargin: Theme.space.xs
            anchors.topMargin: line.twoLines ? Theme.space.xs : 0
            anchors.bottomMargin: line.twoLines ? Theme.space.xs : 0
            rowSpacing: 0
            columnSpacing: Theme.space.s

            Rectangle {
                id: accent
                objectName: "accent"
                Layout.row: 0
                Layout.column: 0
                Layout.rowSpan: line.twoLines ? 2 : 1
                Layout.preferredWidth: Theme.size.mixerAccentWidth
                Layout.preferredHeight: line.twoLines ? Theme.size.mixerRowTwoLines - 2 * Theme.space.s : Theme.size.mixerAccentHeight
                radius: width / 2
                color: line.hue
                border.width: line.edge.a > 0 ? Theme.size.paleEdge : 0
                border.color: line.edge
                opacity: line.look === "active" ? 1 : line.look === "inactive" ? Theme.disabledOpacity : Theme.faintOpacity
                Behavior on color { ColorFade {} }
                Behavior on opacity { NumberFade {} }
                // wider under the mouse, without moving the row: it shows what belongs together
                transform: Scale {
                    origin.x: Theme.size.mixerAccentWidth / 2
                    xScale: accentHover.hovered ? Theme.size.mixerAccentHover / Theme.size.mixerAccentWidth : 1
                    Behavior on xScale { NumberFade {} }
                }
                HoverHandler {
                    id: accentHover
                    // more than the thin bar to aim at
                    margin: Theme.space.xs
                    cursorShape: Qt.WhatsThisCursor
                }
                ToolTip.visible: accentHover.hovered
                ToolTip.text: "Shows what belongs together"
                ToolTip.delay: Theme.tipDelay
            }
            // a channel with rows under it folds them with its chevron, else the icon of the row; the icon of a stream
            // plays or pauses its media player
            AbstractButton {
                id: fold
                objectName: "fold"
                readonly property bool folds: line.row.children > 0
                readonly property bool plays: !folds && line.row.playPause && line.mixer.hasPlayers
                Layout.row: 0
                Layout.column: 1
                enabled: folds || plays
                focusPolicy: enabled ? Qt.TabFocus : Qt.NoFocus
                padding: 0
                implicitWidth: glyph.width
                implicitHeight: glyph.height
                Accessible.name: plays ? "Play or pause " + line.row.title
                                       : line.row.folded ? "Show the rows of " + line.row.title : "Fold the rows of " + line.row.title
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                contentItem: Icon {
                    id: glyph
                    name: fold.folds ? "chevron-down" : line.row.icon
                    rotation: fold.folds && line.row.folded ? -90 : 0
                    // lit under the mouse only where a click does something
                    color: fold.enabled && fold.hovered ? Theme.colors.text : Theme.colors.text_muted
                    Behavior on rotation { ResizeAnimation {} }
                }
                background: Rectangle {
                    radius: Theme.radius.small
                    color: "transparent"
                    border.width: fold.visualFocus ? Theme.focusWidth : 0
                    border.color: Theme.colors.focus
                }
                ToolTip.visible: hovered && enabled
                ToolTip.text: plays ? "Play or pause " + line.row.title
                                    : (line.row.folded ? "Show the " : "Fold the ") + line.row.children + " rows under " + line.row.title
                ToolTip.delay: Theme.tipDelay
                onClicked: plays ? line.mixer.playPause(line.key) : line.mixer.toggleChannel(line.row.channel)
            }
            // the name: a click opens the details, a drag moves a stream onto an output
            ColumnLayout {
                id: name
                Layout.row: 0
                Layout.column: 2
                Layout.columnSpan: line.twoLines ? 4 : 1
                Layout.fillWidth: line.twoLines
                // under a channel it gives up its indent: the volume bars line up
                Layout.preferredWidth: line.twoLines ? -1 : (line.wide ? Theme.size.mixerNameWidth : Theme.size.mixerNameNarrow) - line.indent
                spacing: 0
                RowLayout {
                    spacing: Theme.space.xs
                    Layout.fillWidth: true
                    Label {
                        objectName: "title"
                        text: line.row.title
                        elide: Text.ElideRight
                        color: line.look === "active" ? Theme.colors.text : Theme.colors.text_muted
                        opacity: line.look === "unavailable" ? Theme.disabledOpacity : 1
                        Layout.fillWidth: true
                    }
                    // a held row: why it stays and how long, also in a compact row (it has no subtitle)
                    HoldBadge {
                        mixer: line.mixer
                        key: line.key
                        row: line.row
                        hue: line.hue
                    }
                }
                Label {
                    objectName: "subtitle"
                    visible: !line.compact && line.row.subtitle !== ""
                    text: line.row.subtitle
                    elide: Text.ElideRight
                    color: Theme.colors.text_muted
                    font.pointSize: Theme.fontSize.caption
                    Layout.fillWidth: true
                }
                HoverHandler { id: nameHover }
                ToolTip.visible: nameHover.hovered && !drag.active && line.row.tip !== ""
                ToolTip.text: line.row.tip
                ToolTip.delay: Theme.tipDelay
                TapHandler { onTapped: line.mixer.toggleDetails(line.key) }
                DragHandler {
                    id: drag
                    // where the name was in the layer of the drag when it started
                    property point start: Qt.point(0, 0)
                    enabled: line.row.drag !== "" && line.dragLayer !== null
                    target: null
                    onActiveChanged: {
                        if (active) {
                            start = name.mapToItem(line.dragLayer, 0, 0)
                            ghost.parent = line.dragLayer
                        } else {
                            ghost.Drag.drop()
                            ghost.parent = name
                        }
                    }
                }
            }
            // the volume
            Item {
                Layout.row: line.twoLines ? 1 : 0
                Layout.column: line.twoLines ? 2 : 3
                Layout.columnSpan: line.twoLines ? 2 : 1
                Layout.fillWidth: true
                Layout.preferredHeight: volumeBar.implicitHeight
                VolumeBar {
                    id: volumeBar
                    objectName: "slider"
                    anchors.fill: parent
                    // where it ends: 150 %, 100 % without volumes above it, or the channel's own end; a custom channel's
                    // bar is its value in percent of its range, written in its own units
                    scale: line.row.custom ? line.mixer.customScale(line.key)
                        : line.mixer.scaleFor(line.row.minVolume, line.row.maxVolume, line.row.scaleEnd)
                    enabled: line.row.hasVolume
                    value: line.row.volume
                    hue: line.hue
                    muted: line.row.muted
                    inactive: line.look !== "active"
                    edge: line.edge
                    onMoved: percent => line.mixer.setVolume(line.key, percent)
                }
                // a channel of an older daemon has no volume here: why, over the bar
                HoverHandler { id: barHover; enabled: !line.row.hasVolume }
                HoverTip { visible: barHover.hovered; text: line.row.note }
            }
            // the meter beside it: not on the volume's track, its level is another scale
            LevelMeter {
                objectName: "meter"
                Layout.row: line.twoLines ? 1 : 0
                Layout.column: 4
                opacity: line.mixer.meters && line.row.hasVolume ? 1 : 0
                compact: line.compact
                level: line.level
                tones: line.mixer.meterTones
            }
            // the volume in percent, and in decibels under it (in a compact row only in the tooltip of the bar)
            Column {
                visible: !(line.compact && line.narrow)
                Layout.row: line.twoLines ? 1 : 0
                Layout.column: 5
                Layout.preferredWidth: Theme.size.mixerPercentWidth
                Label {
                    objectName: "volume"
                    width: parent.width
                    horizontalAlignment: Text.AlignRight
                    // a custom channel: its value as its format writes it, where the drag is during one
                    text: !line.row.hasVolume ? ""
                        : line.row.custom ? (volumeBar.dragging ? volumeBar.scale.text(volumeBar.shown) : line.row.valueText)
                        : Math.round(volumeBar.shown) + " %"
                    color: line.row.muted ? Theme.colors.text_muted : Theme.colors.text
                }
                Label {
                    objectName: "volume_db"
                    visible: !line.compact && line.row.hasVolume && !line.row.custom
                    width: parent.width
                    horizontalAlignment: Text.AlignRight
                    text: line.mixer.decibelText(Math.round(volumeBar.shown))
                    font.pointSize: Theme.fontSize.caption
                    color: Theme.colors.text_muted
                }
            }
            IconButton {
                objectName: "mute"
                Layout.row: 0
                Layout.column: 6
                // a custom channel has no Mute of its own: its buttons are those of the strip
                enabled: line.row.hasVolume && !line.row.custom
                opacity: line.row.custom ? 0 : 1
                iconName: line.row.muted ? (line.row.isInput ? "microphone-off" : "volume-off")
                                         : (line.row.isInput ? "microphone" : "volume-high")
                iconColor: line.row.muted ? Theme.hardware.mute : null
                tip: line.row.muteTip
                onClicked: line.mixer.toggleMute(line.key)
            }
            IconButton {
                objectName: "default"
                Layout.row: 0
                Layout.column: 7
                enabled: line.row.canDefault
                opacity: line.row.canDefault ? 1 : 0
                iconName: line.row.isDefault ? "check-circle" : "check-circle-outline"
                iconColor: line.row.isDefault ? Theme.colors.success : null
                tip: line.row.defaultTip
                onClicked: if (!line.row.isDefault) line.mixer.makeDefault(line.key)
            }
            // where it plays to, or the choices of a channel; in a narrow window, in the details
            RouteBox {
                visible: !line.narrow && row.routeControl !== ""
                Layout.row: 0
                Layout.column: 8
                Layout.preferredWidth: line.wide ? Theme.size.mixerRouteWidth : Theme.size.mixerRouteNarrow
                row: line.row
                onPicked: index => line.mixer.pickRoute(line.key, index)
            }
            Item {
                // the room of a dropdown in a row without one, so the tags line up
                visible: !line.narrow && line.row.routeControl === "" || line.row.buttons.length > 0
                Layout.row: 0
                Layout.column: 8
                Layout.preferredWidth: line.wide ? Theme.size.mixerRouteWidth : Theme.size.mixerRouteNarrow
                Layout.preferredHeight: buttons.implicitHeight
                // the buttons of a custom channel whose press does something, lit as their LEDs
                Row {
                    id: buttons
                    spacing: Theme.space.xs
                    Repeater {
                        model: line.row.buttons
                        ToolButton {
                            required property var modelData
                            objectName: "press_" + modelData.name
                            text: modelData.text
                            checked: modelData.on
                            palette.buttonText: modelData.on ? Theme.hardware[modelData.name] : Theme.colors.text
                            ToolTip.visible: hovered && modelData.tip !== ""
                            ToolTip.text: modelData.tip
                            ToolTip.delay: Theme.tipDelay
                            onClicked: line.mixer.press(line.key, modelData.name)
                        }
                    }
                }
            }
            StripTag {
                Layout.row: 0
                Layout.column: 9
                number: line.row.strip
                hue: line.row.stripColor
                HoverHandler { id: tagHover; cursorShape: Qt.WhatsThisCursor }
            }
            IconButton {
                objectName: "details"
                Layout.row: 0
                Layout.column: 10
                iconName: line.row.expanded ? "chevron-up" : "chevron-down"
                tip: line.row.expanded ? "Hide the details" : "Details"
                onClicked: line.mixer.toggleDetails(line.key)
            }
        }
    }

    Reveal {
        id: details
        anchors.top: main.bottom
        width: parent.width
        shown: line.row.expanded
        RowDetails {
            // under the name of the row: they belong to it, also in a row under a channel
            x: grid.x + name.x
            row: line.row
            key: line.key
            mixer: line.mixer
            withRoute: line.narrow
            hue: line.hue
            edge: line.edge
        }
    }

    // what follows the mouse while the name is dragged onto an output or input
    Rectangle {
        id: ghost
        visible: drag.active
        x: drag.active ? drag.start.x + drag.activeTranslation.x : 0
        y: drag.active ? drag.start.y + drag.activeTranslation.y : 0
        width: ghostText.implicitWidth + 2 * Theme.space.m
        height: ghostText.implicitHeight + Theme.space.s
        radius: height / 2
        color: Theme.colors.accent
        Label {
            id: ghostText
            anchors.centerIn: parent
            text: line.row.title + (line.row.section === "playback" ? " → an output" : " → an input")
            color: Theme.colors.on_accent
        }
        Drag.active: drag.active
        Drag.keys: [line.row.drag]
        Drag.source: line
        Drag.hotSpot.x: width / 2
        Drag.hotSpot.y: height / 2
    }

    DropArea {
        id: dropArea
        anchors.fill: parent
        enabled: line.row.drop !== ""
        keys: [line.row.drop]
        onDropped: drop => line.mixer.drop(drop.source.key, line.key)
    }
}
