// The page Channels: the channels and pools in a list on the left (Add, Duplicate, Remove under it), and on the right
// what the one picked is: its id, where it is used, and its form. The page is an `EntryPage`; a channel has the
// sound it makes at the right of its entry.
import QtQuick
import XTouch
import XTouch.Slots

EntryPage {
    id: page
    entries: app.channels
    entity: "channel"
    heading: "Channels"
    removeTip: "Remove the channel or pool (Del)"
    objectName: "channels_page"

    Component.onCompleted: entries.prebuild()

    trailing: Component {
        SoundBadge {
            property var row: ({})
            objectName: "sound"
            visible: row.sound !== ""
            channel: row.sound
            kind: row.soundKind
            hue: Theme.colors.channel
        }
    }

    ChannelInspector {
        channels: page.entries
        onSlotPicked: slot => page.showSlot(slot)
    }
}
