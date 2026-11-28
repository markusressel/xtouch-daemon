// The names `auto` strips show for applications: a row each (the application as the sound server reports it, and the
// label of up to 7 characters), added and removed in place. A name that is empty or twice is marked.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls
import XTouch.Forms

SettingsScroll {
    id: pane
    required property QtObject app
    readonly property QtObject aliases: app.settings.aliases
    readonly property QtObject tools: app.settings.sections.device.form.tools
    // the shares of the width of the name and of the label (the button to remove a row takes its own)
    readonly property int nameShare: 6
    readonly property int labelShare: 4

    spacing: Theme.space.m

    SectionTitle {
        title: "Aliases"
        name: "aliases"
    }
    HelpLabel { width: parent.width; text: pane.tools.help(pane.aliases.help, Theme.mode, pane.aliases.link, "") }

    Card {
        width: parent.width

        RowLayout {
            width: parent.width
            spacing: Theme.space.s
            Label {
                text: "Application, as the sound server reports it"
                color: Theme.colors.text_muted
                font.pointSize: Theme.fontSize.caption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.horizontalStretchFactor: pane.nameShare
            }
            Label {
                text: "Label (up to " + pane.aliases.labelWidth + " characters)"
                color: Theme.colors.text_muted
                font.pointSize: Theme.fontSize.caption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.horizontalStretchFactor: pane.labelShare
            }
            // as wide as the button to remove a row, so the columns of the rows and of this line match
            Item { Layout.preferredWidth: Theme.controlHeight }
        }

        AnimatedList {
            id: list
            objectName: "alias_list"
            width: parent.width
            spacing: Theme.space.xs
            model: pane.aliases.rows

            delegate: Item {
                id: line
                required property string key
                required property var row
                objectName: "alias_" + key
                width: ListView.view.width
                height: Theme.controlHeight

                // the field of the application name gets the focus (a new row)
                function focusName() { name.forceActiveFocus() }

                RowLayout {
                    anchors.fill: parent
                    spacing: Theme.space.s
                    TextField {
                        id: name
                        objectName: "alias_name_" + line.key
                        placeholderText: "e.g. WEBRTC VoiceEngine"
                        problem: line.row.nameProblem
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                        Layout.horizontalStretchFactor: pane.nameShare
                        onTextEdited: { pane.aliases.setName(line.key, text); suggestions.refresh(text) }
                        onActiveFocusChanged: if (activeFocus) suggestions.refresh(text)
                        onPressed: if (!suggestions.opened) suggestions.refresh(text)
                        Keys.onPressed: event => { if (suggestions.handleKey(event)) event.accepted = true }
                        SuggestionList {
                            id: suggestions
                            field: name
                            provider: text => pane.aliases.suggestions(text, Theme.mode)
                            onPicked: value => { name.text = value; pane.aliases.setName(line.key, value) }
                        }
                    }
                    TextField {
                        id: alias
                        objectName: "alias_alias_" + line.key
                        maximumLength: pane.aliases.labelWidth
                        placeholderText: "e.g. Discord"
                        problem: line.row.aliasProblem
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                        Layout.horizontalStretchFactor: pane.labelShare
                        onTextEdited: pane.aliases.setAlias(line.key, text)
                    }
                    IconButton {
                        objectName: "alias_remove_" + line.key
                        iconName: "delete-outline"
                        tip: "Remove the alias"
                        onClicked: pane.aliases.remove(line.key)
                    }
                }
                // only the texts that differ are set: typing is not disturbed
                Binding { target: name; property: "text"; value: line.row.name; restoreMode: Binding.RestoreNone }
                Binding { target: alias; property: "text"; value: line.row.alias; restoreMode: Binding.RestoreNone }
            }
        }

        ProblemText {
            objectName: "alias_problems"
            width: parent.width
            text: pane.aliases.rest.join("\n")
        }

        Button {
            objectName: "alias_add"
            icon.source: "image://icon/plus"
            text: "Add alias"
            onClicked: {
                pane.aliases.add()
                // the row is made after the model changed: its field gets the focus in the next turn of the loop
                Qt.callLater(() => {
                    const item = list.itemAtIndex(list.count - 1)
                    if (item) item.focusName()
                })
            }
        }
    }
}
