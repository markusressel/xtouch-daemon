// A heading between the rows of a `DetailsPopover`: the rows after it are of another kind, e.g. the states after the
// mode. `row` is its map from `Details` (`title` and `text`).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch

ColumnLayout {
    required property var row
    spacing: Theme.space.xs

    Label {
        text: row.title
        font.bold: true
        Layout.topMargin: Theme.space.xs
    }
    HelpText {
        visible: row.text !== ""
        text: row.text
        textFormat: Text.RichText
        Layout.fillWidth: true
    }
}
