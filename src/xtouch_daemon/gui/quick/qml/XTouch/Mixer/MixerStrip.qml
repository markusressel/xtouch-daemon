// A strip of the mixer, as a strip of the device: the encoder with its ring (the balance), the LCD in the color of its
// channel, its buttons (the choices of a channel, its even loudness, where a stream plays to, the default of an output),
// the motor fader with the meter beside it, Mute, and the tag with the number of the strip of the control surface that
// shows it now. The strip (`row`) is complete; the backend (`mixer`) does the changes. A stream or recording is dragged
// by its LCD onto an output or input.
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
    implicitWidth: compact ? Theme.size.mixerStripCompact : Theme.size.mixerStripWidth

    // the light of the strip that the control surface shows, or of an output a stream is dragged onto
    Rectangle {
        anchors.fill: body
        anchors.margins: -Theme.space.xxs
        radius: Theme.radius.large + Theme.space.xxs
        color: "transparent"
        border.width: Theme.space.xxs
        border.color: strip.dropping ? Theme.colors.accent
            : Theme.tint(strip.stripLight, strip.highlighted ? 1 : strip.row.strip > 0 ? Theme.wash.outline : 0)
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

    ColumnLayout {
        id: column
        anchors.fill: parent
        anchors.margins: Theme.space.s
        spacing: Theme.space.s

        BalanceKnob {
            objectName: "balance"
            visible: !strip.compact
            enabled: strip.row.hasBalance
            balance: strip.row.balance
            tip: strip.row.hasBalance ? "Balance: turn or drag sideways, double-click to center" : "No balance: it has one channel"
            Layout.alignment: Qt.AlignHCenter
            onTurned: steps => strip.mixer.turnBalance(strip.key, steps)
            onCentered: strip.mixer.setBalance(strip.key, 0)
        }

        StripLcd {
            id: lcd
            objectName: "lcd"
            hue: strip.row.color
            lit: strip.row.lit
            upper: strip.row.title
            lower: strip.row.detail
            font: strip.mixer.lcdFont
            implicitHeight: strip.compact ? Theme.size.mixerLcdCompact : Theme.size.mixerLcdHeight
            Layout.fillWidth: true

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

        // the buttons: as many rows as the strip with the most has, so the faders line up
        Item {
            Layout.fillWidth: true
            implicitHeight: strip.mixer.keyRows * (Theme.size.mixerKeyHeight + Theme.space.xs)
            visible: strip.mixer.keyRows > 0

            Column {
                width: parent.width
                spacing: Theme.space.xs

                Repeater {
                    model: strip.row.choices
                    StripKey {
                        required property var modelData
                        objectName: "choice_" + modelData.value
                        width: parent.width
                        text: modelData.text
                        face: strip.mixer.printFont
                        led: Theme.hardware.select
                        lit: modelData.checked
                        enabled: modelData.enabled
                        tip: modelData.tip
                        onClicked: strip.mixer.pick(strip.key, "choose", modelData.value)
                    }
                }
                Row {
                    visible: strip.row.hasLoudness
                    width: parent.width
                    spacing: Theme.space.xs
                    StripKey {
                        objectName: "loudness"
                        width: strip.compact ? parent.width : (parent.width - Theme.space.xs) / 2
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
                        visible: !strip.compact
                        width: (parent.width - Theme.space.xs) / 2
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
                }
                StripKey {
                    id: targetKey
                    objectName: "target"
                    visible: !strip.compact && strip.row.targetText !== ""
                    width: parent.width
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
                    width: parent.width
                    text: "DEFAULT"
                    face: strip.mixer.printFont
                    led: Theme.hardware.select
                    lit: strip.row.isDefault
                    tip: strip.row.isDefault ? "The default: new sound goes here" : "Make it the default"
                    onClicked: if (!strip.row.isDefault) strip.mixer.makeDefault(strip.key)
                }
                Row {
                    visible: !strip.compact && (strip.row.ports.length > 0 || strip.row.profiles.length > 0)
                    width: parent.width
                    spacing: Theme.space.xs
                    readonly property int keys: (strip.row.ports.length > 0 ? 1 : 0) + (strip.row.profiles.length > 0 ? 1 : 0)
                    StripKey {
                        id: portKey
                        objectName: "port"
                        visible: strip.row.ports.length > 0
                        width: (parent.width - (parent.keys - 1) * Theme.space.xs) / parent.keys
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
                        visible: strip.row.profiles.length > 0
                        width: (parent.width - (parent.keys - 1) * Theme.space.xs) / parent.keys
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
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: Theme.size.mixerFaderMinimum
            spacing: Theme.space.xs

            StripFader {
                id: fader
                objectName: "fader"
                volume: strip.row.volume
                maxVolume: strip.mixer.maxVolume
                muted: strip.row.muted
                face: strip.mixer.printFont
                scaleShown: !strip.compact
                tip: strip.mixer.volumeText(fader.shown) + "\nWheel: steps · double-click: 100 % · middle button: Mute"
                Layout.fillWidth: true
                Layout.fillHeight: true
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
                Layout.fillHeight: true
            }
        }

        Text {
            objectName: "volume"
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: Math.round(fader.shown) + " %"
            font: strip.mixer.lcdFont
            color: strip.row.muted ? Theme.hardware.print_dim : Theme.hardware.print
        }

        StripKey {
            objectName: "mute"
            Layout.fillWidth: true
            text: "MUTE"
            face: strip.mixer.printFont
            led: Theme.hardware.mute
            lit: strip.row.muted
            tip: strip.row.muted ? "Muted: click to unmute" : "Mute"
            onClicked: strip.mixer.toggleMute(strip.key)
        }

        // the light tag at the bottom of the device: the number of the strip that shows it
        Rectangle {
            objectName: "tag"
            Layout.alignment: Qt.AlignHCenter
            implicitWidth: tagText.implicitWidth + 2 * Theme.space.s
            implicitHeight: tagText.implicitHeight + Theme.space.xxs
            radius: Theme.radius.small
            color: strip.row.strip > 0 ? Theme.hardware.tag : "transparent"
            Behavior on color { ColorFade {} }
            Text {
                id: tagText
                anchors.centerIn: parent
                text: strip.row.strip > 0 ? strip.row.strip : " "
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
