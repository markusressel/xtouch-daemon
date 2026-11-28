// The steps of why a slot shows what it shows, a line each: a mark (passed, held, shown, dark), the candidate and why
// it passed or was held. The last line, the one that decides, is in bold.
import QtQuick
import QtQuick.Layouts
import XTouch
import XTouch.Controls

AnimatedList {
    id: steps
    required property QtObject slots
    spacing: Theme.space.xs
    model: steps.slots.whySteps
    delegate: RowLayout {
        id: step
        required property var row
        required property string key
        width: ListView.view.width
        spacing: Theme.space.s
        Text {
            Layout.alignment: Qt.AlignTop
            text: step.row.mark
            color: Theme.colors[step.row.color]
            font.bold: true
            font.pointSize: Theme.fontSize.body
        }
        Text {
            Layout.alignment: Qt.AlignTop
            text: step.row.subject
            color: step.row.final ? Theme.colors.text : Theme.colors.text_muted
            font.bold: step.row.final
            font.pointSize: Theme.fontSize.body
        }
        RichFadeText {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            markup: step.row.reason
        }
    }
}
