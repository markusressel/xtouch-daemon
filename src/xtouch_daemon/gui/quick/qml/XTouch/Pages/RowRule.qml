// The rule of a row of a card, in one line: its number, when it applies (chips), what it shows (a chip with the colors of
// the LCD, or `nothing` with swatches for a dark strip), the sound of the channel and the options of the place. The
// tips of its parts are counted in `tipGroup`, whose own tip waits while one of them shows (see `HoverTip.group`).
import QtQuick
import QtQuick.Layouts
import XTouch
import XTouch.Controls
import XTouch.Slots

RowLayout {
    id: rule
    // a row of a card (`slots_data.candidate_data`)
    required property var row
    // `row.chips` and `row.swatches` as lists that stay the same objects while their content does (see `StableValue`)
    required property var chips
    required property var swatches
    // the item with `tipsOver`: the row
    required property Item tipGroup
    // a chip in a narrow card gets less room and cuts its text at the end, but keeps this much
    readonly property real leastChip: 3 * Theme.space.l

    spacing: Theme.space.s

    Text {
        Layout.preferredWidth: Theme.space.m
        text: rule.row.number
        color: Theme.colors.text_muted
        font.pointSize: Theme.fontSize.body
    }
    FadeText {
        visible: text !== ""
        text: rule.row.lead
        color: Theme.colors.text_muted
    }
    Repeater {
        model: rule.chips
        RowLayout {
            id: part
            required property var modelData
            Layout.fillWidth: true
            Layout.maximumWidth: implicitWidth
            spacing: Theme.space.s
            Text {
                visible: part.modelData.or === true
                text: "or"
                color: Theme.colors.text_muted
                font.pointSize: Theme.fontSize.body
            }
            Chip {
                objectName: "chip"
                Layout.fillWidth: true
                Layout.maximumWidth: implicitWidth
                Layout.minimumWidth: Math.min(implicitWidth, rule.leastChip)
                text: part.modelData.text
                entity: part.modelData.kind === "presence" ? "presence" : "state"
                HoverTip { text: part.modelData.tip; group: rule.tipGroup }
            }
        }
    }
    Text {
        visible: rule.row.candidate
        text: "→"
        color: Theme.colors.text_muted
        font.pointSize: Theme.fontSize.body
    }
    FadeText {
        objectName: "nothing"
        visible: rule.row.nothing
        Layout.fillWidth: true
        Layout.maximumWidth: implicitWidth
        elide: Text.ElideRight
        text: rule.row.show
        color: Theme.colors.text_muted
    }
    Repeater {
        model: rule.row.nothing ? rule.swatches : []
        Swatch {
            id: lcd
            required property var modelData
            required property int index
            color: modelData
            HoverTip { text: rule.row.swatchTips[lcd.index]; group: rule.tipGroup }
        }
    }
    Chip {
        objectName: "shows"
        visible: !rule.row.nothing
        Layout.fillWidth: true
        Layout.maximumWidth: implicitWidth
        Layout.minimumWidth: Math.min(implicitWidth, rule.leastChip)
        text: rule.row.show
        entity: "channel"
        filled: true
        swatches: rule.swatches
        HoverTip { text: rule.row.showTip; group: rule.tipGroup }
    }
    // its size is its own (`SoundBadge`): its room is kept while the channel has no sound
    SoundBadge {
        id: sound
        objectName: "sound"
        visible: rule.row.sound !== ""
        channel: rule.row.sound
        kind: rule.row.soundKind
        hue: Theme.colors.channel
        HoverTip { text: sound.active ? rule.row.sound + " has sound now" : ""; group: rule.tipGroup }
    }
    Text {
        objectName: "options"
        visible: rule.row.options !== ""
        Layout.fillWidth: true
        text: rule.row.options
        elide: Text.ElideRight
        color: Theme.colors.text_muted
        font.pointSize: Theme.fontSize.body
        HoverTip { text: rule.row.optionsTip; group: rule.tipGroup }
    }
    // takes the room the options leave (they take it all when there are some)
    Item { Layout.fillWidth: rule.row.options === "" }
}
