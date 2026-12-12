// A choice of a channel that it doesn't control now, under the channel: a low row with its label, what a click does
// ("switches the card's profile") or why it can't ("not connected"), and the volume its output had last, dim. A
// click switches the channel to it through the daemon, as Select does on the control surface.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

AbstractButton {
    id: choice
    required property string key
    required property var row
    required property QtObject mixer
    // the list: as in `MixerRow`, it says which row the others relate to
    property Item host: null

    readonly property color hue: Theme.lcd[row.color] !== undefined && row.color !== "off" ? Theme.lcd[row.color] : Theme.colors.accent
    readonly property string relation: host === null || host.focusKey === "" || host.focusKey === key ? ""
        : host.focusLinks.indexOf(key) >= 0 ? "related" : "dim"

    objectName: "strip_" + key
    enabled: row.canChoose
    focusPolicy: enabled ? Qt.TabFocus : Qt.NoFocus
    hoverEnabled: true
    padding: 0
    implicitHeight: Theme.size.mixerRowCompact
    opacity: relation === "dim" ? Theme.focusDim : 1
    Behavior on opacity { NumberFade {} }
    Accessible.name: row.title + ": " + row.subtitle
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    onClicked: mixer.pick(row.choiceOf, "choose", row.title)
    onHoveredChanged: if (host) host.hover(key, row.links, hovered)
    Component.onDestruction: if (host) host.hover(key, [], false)

    ToolTip.visible: hovered && row.tip !== ""
    ToolTip.text: row.tip
    ToolTip.delay: Theme.tipDelay

    background: Item {
        Rectangle {
            anchors.fill: parent
            radius: Theme.radius.medium
            color: choice.down ? Theme.tint(Theme.colors.text, Theme.layer.press)
                : choice.hovered && choice.enabled ? Theme.tint(Theme.colors.text, Theme.layer.hover)
                : choice.relation === "related" ? Theme.tint(choice.hue, Theme.wash.rest) : "transparent"
            border.width: choice.visualFocus ? Theme.focusWidth : 0
            border.color: Theme.colors.focus
            Behavior on color { ColorFade {} }
        }
        Rectangle {
            anchors.bottom: parent.bottom
            x: Theme.size.mixerIndent
            width: parent.width - x
            height: 1
            color: Theme.colors.border
        }
        TreeLines {
            anchors.fill: parent
            tree: choice.row.tree
            stem: Theme.space.s + Theme.size.mixerAccentWidth / 2
            indent: Theme.size.mixerIndent
        }
    }

    contentItem: RowLayout {
        spacing: Theme.space.s
        Item { Layout.preferredWidth: Theme.size.mixerIndent }
        Rectangle {
            Layout.preferredWidth: Theme.size.mixerAccentWidth
            Layout.preferredHeight: Theme.size.mixerRowCompact - 2 * Theme.space.s
            radius: width / 2
            color: choice.hue
            opacity: Theme.disabledOpacity
        }
        Icon {
            name: choice.row.icon
            color: Theme.colors.text_muted
        }
        Label {
            objectName: "title"
            text: choice.row.title
            color: choice.row.lit ? Theme.colors.text : Theme.colors.text_muted
        }
        Label {
            objectName: "reason"
            Layout.fillWidth: true
            text: choice.row.subtitle
            elide: Text.ElideRight
            color: Theme.colors.text_muted
            font.pointSize: Theme.fontSize.caption
        }
        Label {
            objectName: "saved_volume"
            visible: choice.row.savedVolume >= 0
            text: choice.row.savedVolume + " %"
            color: Theme.colors.text_muted
            opacity: Theme.disabledOpacity
            ToolTip.visible: savedHover.hovered
            ToolTip.text: "The volume it had last"
            ToolTip.delay: Theme.tipDelay
            HoverHandler { id: savedHover }
        }
        Item { Layout.preferredWidth: Theme.space.s }
    }
}
