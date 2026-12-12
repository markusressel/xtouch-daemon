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
        color: dropArea.containsDrag ? Theme.colors.accent_tint
            : hover.hovered ? Theme.tint(Theme.colors.text, Theme.layer.hover)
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
    HoverHandler {
        id: hover
        onHoveredChanged: if (line.host) line.host.hover(line.key, line.row.links, hovered)
    }

    // the tree: a line from the bar of a channel down along the rows under it, with an elbow to each of them
    readonly property real stem: Theme.space.s + Theme.size.mixerAccentWidth / 2
    readonly property color treeColor: Theme.tint(Theme.colors.text_muted, Theme.wash.outline)
    Rectangle {
        objectName: "tree"
        visible: line.row.tree !== ""
        x: line.stem - width / 2
        y: line.row.tree === "parent" ? accent.y + accent.height + grid.anchors.topMargin : 0
        width: Theme.size.mixerTreeLine
        height: line.row.tree === "last" ? main.height / 2 - y : line.height - y
        color: line.treeColor
    }
    Rectangle {
        visible: line.child
        x: line.stem
        y: main.height / 2 - height / 2
        width: line.indent - Theme.space.xs
        height: Theme.size.mixerTreeLine
        color: line.treeColor
    }

    // a held row (its stream went): a bar in its color along the bottom edge that drains until the row goes. It
    // animates over the time left (real time, not a `Theme` duration) and starts anew when the time does.
    Rectangle {
        id: countdown
        objectName: "countdown"
        property real share: 0
        property string badge: ""
        // the end of the time the bar drains to: a touch on the row moves it, and the bar starts anew
        property real until: 0
        visible: line.row.held
        anchors.bottom: parent.bottom
        height: Theme.size.mixerCountdown
        width: parent.width * share
        radius: height / 2
        color: line.hue

        function restart() {
            drain.stop()
            until = line.row.holdUntil
            if (!line.row.held) return
            const timer = line.mixer.holdTimer(line.key)
            share = timer.share
            badge = timer.text
            drain.duration = timer.ms
            drain.start()
        }
        NumberAnimation { id: drain; target: countdown; property: "share"; to: 0 }
        Timer {
            interval: 1000
            repeat: true
            running: line.row.held
            onTriggered: countdown.badge = line.mixer.holdTimer(line.key).text
        }
        Connections {
            target: line
            function onRowChanged() { if (line.row.holdUntil !== countdown.until) countdown.restart() }
        }
        Component.onCompleted: restart()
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
                opacity: line.row.lit ? 1 : Theme.disabledOpacity
                Behavior on color { ColorFade {} }
                Behavior on opacity { NumberFade {} }
            }
            // a channel with rows under it folds them with its chevron, else the icon of the row
            AbstractButton {
                id: fold
                objectName: "fold"
                readonly property bool folds: line.row.children > 0
                Layout.row: 0
                Layout.column: 1
                enabled: folds
                focusPolicy: folds ? Qt.TabFocus : Qt.NoFocus
                padding: 0
                implicitWidth: glyph.width
                implicitHeight: glyph.height
                Accessible.name: line.row.folded ? "Show the rows of " + line.row.title : "Fold the rows of " + line.row.title
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                contentItem: Icon {
                    id: glyph
                    name: fold.folds ? "chevron-down" : line.row.icon
                    rotation: fold.folds && line.row.folded ? -90 : 0
                    color: fold.hovered ? Theme.colors.text : Theme.colors.text_muted
                    Behavior on rotation { ResizeAnimation {} }
                }
                background: Rectangle {
                    radius: Theme.radius.small
                    color: "transparent"
                    border.width: fold.visualFocus ? Theme.focusWidth : 0
                    border.color: Theme.colors.focus
                }
                ToolTip.visible: hovered && folds
                ToolTip.text: (line.row.folded ? "Show the " : "Fold the ") + line.row.children + " rows under " + line.row.title
                ToolTip.delay: Theme.tipDelay
                onClicked: line.mixer.toggleChannel(line.row.channel)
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
                Label {
                    objectName: "title"
                    text: line.row.title
                    elide: Text.ElideRight
                    opacity: line.row.lit ? 1 : Theme.disabledOpacity
                    Layout.fillWidth: true
                }
                Label {
                    objectName: "subtitle"
                    visible: !line.compact && line.row.subtitle !== ""
                    // a held row: why it stays, and how long (the badge, every second)
                    text: line.row.held && countdown.badge !== "" ? countdown.badge : line.row.subtitle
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
                    scale: line.mixer.volumeScale
                    enabled: line.row.hasVolume
                    value: line.row.volume
                    hue: line.hue
                    muted: line.row.muted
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
                    text: line.row.hasVolume ? Math.round(volumeBar.shown) + " %" : ""
                    color: line.row.muted ? Theme.colors.text_muted : Theme.colors.text
                }
                Label {
                    objectName: "volume_db"
                    visible: !line.compact && line.row.hasVolume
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
                enabled: line.row.hasVolume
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
                visible: !line.narrow && line.row.routeControl === ""
                Layout.row: 0
                Layout.column: 8
                Layout.preferredWidth: line.wide ? Theme.size.mixerRouteWidth : Theme.size.mixerRouteNarrow
            }
            StripTag {
                Layout.row: 0
                Layout.column: 9
                number: line.row.strip
                hue: line.row.stripColor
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
            x: Theme.space.s + Theme.size.mixerAccentWidth + Theme.space.s
            row: line.row
            key: line.key
            mixer: line.mixer
            withRoute: line.narrow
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
