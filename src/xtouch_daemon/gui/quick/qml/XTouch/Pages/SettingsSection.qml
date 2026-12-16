// The page of an entry of the settings with sections: for each section its title and help, what is wrong with it as a
// whole, and either a card with a button to add it (while the file has no such section) or the card with the form of
// its options. An entry can have several sections one below the other (the API under the MQTT broker, the four
// profiles of the loudness); the entry of the voice chat clients shows the plugin of each client above its section.
import QtQuick
import XTouch
import XTouch.Controls

SettingsScroll {
    id: pane
    required property QtObject app
    // the entry of the navigation: its `kind` and the names of its `sections`
    required property var entry

    Repeater {
        model: pane.entry.sections
        SectionBlock {
            required property string modelData
            required property int index
            width: parent.width
            app: pane.app
            section: pane.app.settings.sections[modelData]
            // the plugins of the voice chat clients go above the first section only
            plugins: index === 0 && pane.entry.kind === "plugins"
            onRevealed: item => pane.reveal(item, Theme.space.m)
        }
    }
}
