// The page of an entry of the settings with sections: for each section its title and help, what is wrong with it as a
// whole, and either a card with a button to add it (while the file has no such section) or the card with the form of
// its options. An entry can have a second section below the first (the API under the MQTT broker); the entry of the
// voice chat clients shows the plugin of each client above its section.
import QtQuick
import XTouch
import XTouch.Controls

SettingsScroll {
    id: pane
    required property QtObject app
    // the entry of the navigation: its `kind` and the names of its `sections`
    required property var entry
    readonly property QtObject section: app.settings.sections[entry.sections[0]]
    readonly property QtObject second: entry.sections.length > 1 ? app.settings.sections[entry.sections[1]] : null

    SectionBlock {
        width: parent.width
        app: pane.app
        section: pane.section
        plugins: pane.entry.kind === "plugins"
        onRevealed: item => pane.reveal(item, Theme.space.m)
    }
    Loader {
        id: secondBlock
        width: parent.width
        active: pane.second !== null
        sourceComponent: SectionBlock {
            width: secondBlock.width
            app: pane.app
            section: pane.second
            onRevealed: item => pane.reveal(item, Theme.space.m)
        }
    }
}
