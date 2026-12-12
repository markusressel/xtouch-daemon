// A strip of the mixer, as one row with the parts of a strip of the device: the LCD in the color of its channel at the
// left, the encoder with its ring (the balance), the motor fader lying with the meter along it, the volume, Mute, its
// buttons (the choices of a channel, its even loudness, where a stream plays to, the default of an output), and the tag
// with the number of the strip of the control surface that shows it now. The strip (`row`) is complete; the backend
// (`mixer`) does the changes. A stream or recording is dragged by its LCD onto an output or input.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Item {
    id: strip
    required property string key
    required property var row
    required property QtObject mixer
    property bool compact: false
    // the strip of the control surface under the mouse shows this one
    property bool highlighted: false
    // where a dragged LCD is drawn, over every strip
    property Item dragLayer: null

    readonly property int level: mixer.levels[key] !== undefined ? mixer.levels[key] : 0
    readonly property color stripLight: Theme.lcd[row.stripColor] !== undefined ? Theme.lcd[row.stripColor] : Theme.lcd.white
    readonly property bool dropping: dropArea.containsDrag

    objectName: "strip_" + key
    implicitHeight: line.implicitHeight + 2 * line.anchors.margins

    // the light of the strip that the control surface shows, or of an output a stream is dragged onto
    Rectangle {
        anchors.fill: body
        anchors.margins: -Theme.space.xxs
        radius: Theme.radius.large + Theme.space.xxs
        color: "transparent"
        border.width: Theme.space.xxs
        border.color: strip.dropping ? Theme.colors.accent
            : Theme.tint(strip.stripLight, strip.highlighted ? 1 : strip.row.strip > 0 ? Theme.wash.hover : 0)
        Behavior on border.color { ColorFade {} }
    }

    Rectangle {
        id: body
        anchors.fill: parent
        radius: Theme.radius.large
        border.width: 1
        border.color: Theme.hardware.strip_edge
        gradient: Gradient {
            GradientStop { position: 0; color: Theme.hardware.strip_top }
            GradientStop { position: 1; color: Theme.hardware.strip_bottom }
        }
    }

    RowLayout {
        id: line
        anchors.fill: parent
        anchors.margins: strip.compact ? Theme.space.xs : Theme.space.s
        spacing: strip.compact ? Theme.space.s : Theme.space.m

        StripLcd {
            id: lcd
            objectName: "lcd"
            hue: strip.row.color
            lit: strip.row.lit
            upper: strip.row.title
            lower: strip.row.detail
            oneLine: strip.compact
            leftAligned: true
            font: strip.mixer.lcdFont
            Layout.preferredWidth: strip.compact ? Theme.size.mixerLcdCompactWidth : Theme.size.mixerLcdWidth
            Layout.preferredHeight: strip.compact ? Theme.size.mixerLcdCompact : Theme.size.mixerLcdHeight
            Layout.alignment: Qt.AlignVCenter

            HoverHandler { id: lcdHover }
            ToolTip.visible: lcdHover.hovered && !drag.active && strip.row.tip !== ""
            ToolTip.text: strip.row.tip
            ToolTip.delay: Theme.tipDelay

            DragHandler {
                id: drag
                // where the LCD was in the layer of the drag when it started
                property point start: Qt.point(0, 0)
                enabled: strip.row.drag !== "" && strip.dragLayer !== null
                target: null
                onActiveChanged: {
                    if (active) {
                        start = lcd.mapToItem(strip.dragLayer, 0, 0)
                        ghost.parent = strip.dragLayer
                    } else {
                        ghost.Drag.drop()
                        ghost.parent = lcd
                    }
                }
            }
        }

        BalanceKnob {
            objectName: "balance"
            visible: !strip.compact
            enabled: strip.row.hasBalance
            balance: strip.row.balance
            tip: strip.row.hasBalance ? "Balance: turn or drag sideways, double-click to center" : "No balance: it has one channel"
            Layout.alignment: Qt.AlignVCenter
            // a channel has no balance of its own: the knob keeps its place, so the faders line up
            opacity: strip.row.section === "channels" ? 0 : enabled ? 1 : Theme.disabledOpacity
            onTurned: steps => strip.mixer.turnBalance(strip.key, steps)
            onCentered: strip.mixer.setBalance(strip.key, 0)
        }

        // the bay of the fader, as the panel of the device around it: the fader with the meter along it, loud at the
        // right; for a channel the mixer can't set, why
        Rectangle {
            id: bay
            Layout.fillWidth: true
            Layout.minimumWidth: Theme.size.mixerFaderMinimum
            Layout.maximumWidth: Theme.size.mixerFaderMaximum
            Layout.alignment: Qt.AlignVCenter
            implicitHeight: faderColumn.implicitHeight + 2 * Theme.space.xs
            radius: Theme.radius.medium
            color: Theme.hardware.panel_bottom
            border.width: 1
            border.color: Theme.hardware.strip_edge

            ColumnLayout {
                id: faderColumn
                visible: strip.row.hasVolume
                anchors.fill: parent
                anchors.leftMargin: Theme.space.s
                anchors.rightMargin: Theme.space.s
                anchors.topMargin: Theme.space.xs
                anchors.bottomMargin: Theme.space.xs
                spacing: Theme.space.xs

                StripFader {
                    id: fader
                    objectName: "fader"
                    volume: strip.row.volume
                    maxVolume: strip.mixer.maxVolume
                    muted: strip.row.muted
                    tip: strip.mixer.volumeText(fader.shown) + "\nShift and the wheel: steps · double-click: 100 % · middle button: Mute"
                    Layout.fillWidth: true
                    onMoved: percent => strip.mixer.setVolume(strip.key, percent)
                    onStepped: steps => strip.mixer.stepVolume(strip.key, steps)
                    onUnity: strip.mixer.setVolume(strip.key, 100)
                    onMuteToggled: strip.mixer.toggleMute(strip.key)
                }
                StripMeter {
                    objectName: "meter"
                    visible: strip.mixer.meters
                    level: strip.level
                    tones: strip.mixer.meterTones
                    // as long as the way of the cap: the clip LED ends where 150 % is
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.size.mixerCapWidth / 2 - Theme.space.xxs
                    Layout.rightMargin: Theme.size.mixerCapWidth / 2 - Theme.space.xxs
                }
            }
            Label {
                objectName: "note"
                visible: !strip.row.hasVolume
                anchors.fill: parent
                anchors.leftMargin: Theme.space.m
                anchors.rightMargin: Theme.space.m
                verticalAlignment: Text.AlignVCenter
                text: strip.row.note
                color: Theme.hardware.print_dim
                elide: Text.ElideRight
            }
        }

        // compact, the tooltip of the fader tells the volume
        Text {
            objectName: "volume"
            visible: !strip.compact
            Layout.preferredWidth: Theme.size.mixerVolumeWidth
            horizontalAlignment: Text.AlignLeft
            text: strip.row.hasVolume ? Math.round(fader.shown) + " %" : ""
            font: strip.mixer.lcdFont
            color: strip.row.muted ? Theme.hardware.print_dim : Theme.hardware.print
        }

        StripKey {
            objectName: "mute"
            enabled: strip.row.hasVolume
            opacity: strip.row.hasVolume ? 1 : 0
            Layout.preferredWidth: Theme.size.mixerKeyWidth
            text: "MUTE"
            face: strip.mixer.printFont
            led: Theme.hardware.mute
            lit: strip.row.muted
            tip: strip.row.muted ? "Muted: click to unmute" : "Mute"
            onClicked: strip.mixer.toggleMute(strip.key)
        }

        // the buttons: in one row as far as they fit, else in more
        Flow {
            id: keys
            // the widest a button gets: the name of an output may be long
            readonly property real widest: strip.compact ? Theme.size.mixerKeysWidth / 2 : Theme.size.mixerKeysWidth
            // a Flow has no width of its own: the buttons wrap within this one
            Layout.preferredWidth: widest
            Layout.minimumWidth: widest
            Layout.alignment: Qt.AlignVCenter
            spacing: Theme.space.xs

            Repeater {
                model: strip.row.choices
                StripKey {
                    required property var modelData
                    objectName: "choice_" + modelData.value
                    width: Math.min(keys.widest, Math.max(Theme.size.mixerKeyWidth, implicitWidth))
                    text: modelData.text
                    face: strip.mixer.printFont
                    led: Theme.hardware.select
                    lit: modelData.checked
                    enabled: modelData.enabled
                    tip: modelData.tip
                    onClicked: strip.mixer.pick(strip.key, "choose", modelData.value)
                }
            }
            StripKey {
                objectName: "loudness"
                visible: strip.row.hasLoudness
                width: Theme.size.mixerKeyWidth
                text: "LOUD"
                face: strip.mixer.printFont
                led: Theme.hardware.solo
                lit: strip.row.loudness
                tip: strip.row.loudness ? "Even loudness is on: click to turn it off" : "Even loudness: each sound as loud as the next"
                onClicked: strip.mixer.toggleLoudness(strip.key)
            }
            StripKey {
                id: profileKey
                objectName: "loudness_profile"
                menu: true
                visible: strip.row.hasLoudness && !strip.compact
                width: Theme.size.mixerKeyWidth
                text: strip.row.loudnessProfile.toUpperCase()
                face: strip.mixer.printFont
                led: Theme.hardware.solo
                enabled: strip.row.loudness
                tip: "The profile of even loudness: how it evens the sound out"
                onClicked: profiles.toggle()
                ChoicePopover {
                    id: profiles
                    anchor: profileKey
                    title: "Even loudness"
                    items: strip.row.loudnessProfiles.map(name => ({ value: name, text: name }))
                    current: strip.row.loudnessProfiles.indexOf(strip.row.loudnessProfile)
                    onPicked: value => strip.mixer.pick(strip.key, "loudness_profile", value)
                }
            }
            StripKey {
                id: targetKey
                objectName: "target"
                menu: true
                visible: !strip.compact && strip.row.targetText !== ""
                width: Math.min(keys.widest, Math.max(2 * Theme.size.mixerKeyWidth, implicitWidth))
                text: strip.row.targetText
                face: strip.mixer.printFont
                led: Theme.hardware.ring
                enabled: strip.row.targets.length > 0
                tip: strip.row.targetTip
                onClicked: targets.toggle()
                ChoicePopover {
                    id: targets
                    anchor: targetKey
                    title: strip.row.section === "playback" ? "Plays to" : "Records"
                    items: strip.row.targets
                    current: strip.row.target
                    onPicked: value => strip.mixer.pick(strip.key, "target", value)
                }
            }
            StripKey {
                objectName: "default"
                visible: !strip.compact && strip.row.canDefault
                width: Theme.size.mixerKeyWidth
                text: "DEFAULT"
                face: strip.mixer.printFont
                led: Theme.hardware.select
                lit: strip.row.isDefault
                tip: strip.row.isDefault ? "The default: new sound goes here" : "Make it the default"
                onClicked: if (!strip.row.isDefault) strip.mixer.makeDefault(strip.key)
            }
            StripKey {
                id: portKey
                objectName: "port"
                menu: true
                visible: !strip.compact && strip.row.ports.length > 0
                width: Theme.size.mixerKeyWidth
                text: "PORT"
                face: strip.mixer.printFont
                led: Theme.hardware.ring
                tip: "The port: where the sound goes on the card"
                onClicked: ports.toggle()
                ChoicePopover {
                    id: ports
                    anchor: portKey
                    title: "Port"
                    items: strip.row.ports
                    current: strip.row.port
                    onPicked: value => strip.mixer.pick(strip.key, "port", value)
                }
            }
            StripKey {
                id: cardKey
                objectName: "profile"
                menu: true
                visible: !strip.compact && strip.row.profiles.length > 0
                width: Theme.size.mixerKeyWidth
                text: "CARD"
                face: strip.mixer.printFont
                led: Theme.hardware.ring
                tip: "The profile of the sound card: which outputs and inputs it has"
                onClicked: cardProfiles.toggle()
                ChoicePopover {
                    id: cardProfiles
                    anchor: cardKey
                    title: "Profile of the card"
                    items: strip.row.profiles
                    current: strip.row.profile
                    onPicked: value => strip.mixer.pick(strip.key, "profile", value)
                }
            }
        }

        // the light tag of the device: the number of the strip that shows it
        Rectangle {
            objectName: "tag"
            Layout.alignment: Qt.AlignVCenter
            implicitWidth: Theme.size.mixerKeyHeight
            implicitHeight: Theme.size.mixerKeyHeight
            radius: Theme.radius.small
            color: strip.row.strip > 0 ? Theme.hardware.tag : "transparent"
            Behavior on color { ColorFade {} }
            Text {
                anchors.centerIn: parent
                text: strip.row.strip > 0 ? strip.row.strip : ""
                font: strip.mixer.printFont
                color: Theme.hardware.tag_text
            }
            HoverHandler { id: tagHover; enabled: strip.row.strip > 0 }
            ToolTip.visible: tagHover.hovered
            ToolTip.text: "Strip " + strip.row.strip + " of the control surface shows it"
            ToolTip.delay: Theme.tipDelay
        }
    }

    // what follows the mouse while the LCD is dragged onto an output or input
    StripLcd {
        id: ghost
        visible: drag.active
        x: drag.active ? drag.start.x + drag.activeTranslation.x : 0
        y: drag.active ? drag.start.y + drag.activeTranslation.y : 0
        width: lcd.width
        height: lcd.height
        hue: strip.row.color
        upper: strip.row.title
        lower: strip.row.section === "playback" ? "→ an output" : "→ an input"
        oneLine: strip.compact
        leftAligned: true
        font: strip.mixer.lcdFont
        opacity: Theme.wash.outline + Theme.wash.hover
        Drag.active: drag.active
        Drag.keys: [strip.row.drag]
        Drag.source: strip
        Drag.hotSpot.x: width / 2
        Drag.hotSpot.y: height / 2
    }

    DropArea {
        id: dropArea
        anchors.fill: parent
        enabled: strip.row.drop !== ""
        keys: [strip.row.drop]
        onDropped: drop => strip.mixer.drop(drop.source.key, strip.key)
    }
}
