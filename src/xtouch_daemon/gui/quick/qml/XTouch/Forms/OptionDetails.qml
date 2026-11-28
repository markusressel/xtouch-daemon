// What stands under the field of an option (see `OptionRow`): what the chosen value means, what the typed text matches,
// a hint with a button to the settings, the help, the note of a secret and the problems. Each line grows in when it has
// something to say. `option` is the row; `titleWidth`, `narrow` and `widest` come from it.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Item {
    id: details
    required property Item option
    // the width the field and its reset button take together, so the lines end where the field does
    property real resetWidth: 0
    readonly property string name: option.spec.name ?? ""
    readonly property var info: option.info
    readonly property var words: option.form.tools.words

    height: stack.height

    Column {
        id: stack
        x: details.option.narrow ? 0 : details.option.titleWidth + Theme.space.s
        width: Math.min(parent.width - x, details.option.narrow ? parent.width : details.option.widest + 2 * Theme.space.s + details.resetWidth)
        spacing: 2

        Reveal {
            width: parent.width
            shown: (details.info.meaning ?? "") !== ""
            HelpLabel {
                objectName: "meaning_" + details.name
                width: parent.width
                text: details.option.form.tools.help(details.info.meaning ?? "", Theme.mode, "", "")
            }
        }
        Reveal {
            width: parent.width
            shown: details.info.matches !== undefined && details.info.matches !== null
            Label {
                objectName: "matches_" + details.name
                width: parent.width
                text: details.info.matches ? details.info.matches.text : ""
                wrapMode: Text.Wrap
                font.pointSize: Theme.fontSize.caption
                color: details.info.matches && !details.info.matches.found ? Theme.colors.warning : Theme.colors.text_muted
                Behavior on color { ColorFade {} }
            }
        }
        Reveal {
            width: parent.width
            shown: details.option.hint !== ""
            Row {
                width: parent.width
                spacing: Theme.space.s
                HelpLabel {
                    width: parent.width - settingsButton.width - parent.spacing
                    text: details.option.form.tools.help(details.option.hint, Theme.mode, "", "")
                }
                Button {
                    id: settingsButton
                    flat: true
                    text: details.words.settings
                    onClicked: details.option.settings()
                }
            }
        }
        Reveal {
            width: parent.width
            shown: details.option.helpHtml !== ""
            HelpLabel {
                objectName: "help_" + details.name
                width: parent.width
                text: details.option.helpHtml
            }
        }
        Reveal {
            width: parent.width
            shown: details.option.kind === "secret"
            HelpLabel { width: parent.width; text: details.words.secretNote }
        }
        ProblemText {
            objectName: "problem_" + details.name
            width: parent.width
            text: details.option.problems
        }
    }
}
