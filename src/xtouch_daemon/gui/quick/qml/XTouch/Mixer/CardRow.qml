// A row of the section Sound cards: the card's name, the outputs and inputs it has in the profile it is in now
// (e.g. Analog Stereo Duplex, HDMI, a Bluetooth codec), and its profile to choose from. The row (`row`) is complete;
// the backend (`mixer`) switches the profile.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Item {
    id: card
    required property string key
    required property var row
    required property QtObject mixer
    property bool narrow: false
    property bool compact: false

    objectName: "strip_" + key
    implicitHeight: compact ? Theme.size.mixerRowCompact : Theme.size.mixerRowHeight

    Rectangle {
        anchors.fill: parent
        radius: Theme.radius.medium
        color: hover.hovered ? Theme.tint(Theme.colors.text, Theme.layer.hover) : "transparent"
        Behavior on color { ColorFade {} }
    }
    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Theme.colors.border
    }
    HoverHandler { id: hover }

    RowLayout {
        anchors.fill: parent
        // the icon stands where the icons of the other rows stand, after the room of their color bar
        anchors.leftMargin: Theme.space.s + Theme.size.mixerAccentWidth + Theme.space.s
        anchors.rightMargin: Theme.space.xs
        spacing: Theme.space.s

        Icon {
            name: card.row.icon
            color: Theme.colors.text_muted
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            Label {
                objectName: "title"
                text: card.row.title
                elide: Text.ElideRight
                color: Theme.colors.text
                Layout.fillWidth: true
            }
            Label {
                objectName: "subtitle"
                visible: !card.compact
                text: card.row.subtitle
                elide: Text.ElideRight
                color: Theme.colors.text_muted
                font.pointSize: Theme.fontSize.caption
                Layout.fillWidth: true
            }
            HoverHandler { id: nameHover }
            ToolTip.visible: nameHover.hovered
            ToolTip.text: card.row.tip
            ToolTip.delay: Theme.tipDelay
        }
        ComboBox {
            objectName: "profile"
            // as wide as the dropdowns of the other rows, and lined up with them
            Layout.preferredWidth: card.narrow || !wide ? Theme.size.mixerRouteNarrow : Theme.size.mixerRouteWidth
            readonly property bool wide: card.width >= Theme.size.mixerWide
            model: card.row.profiles
            textRole: "text"
            currentIndex: card.row.profile
            onActivated: index => card.mixer.pickIndex(card.key, "profile", index)
        }
        // the room of the tag and of the button that opens the details of the other rows: a card has neither
        Item { implicitWidth: Theme.size.mixerTagWidth }
        IconButton {
            iconName: "chevron-down"
            enabled: false
            opacity: 0
            activeFocusOnTab: false
        }
    }
}
