// A choice of a strip a click away: the outputs a stream can play to, the profiles of even loudness, ... `items` is
// `[{value, text}]`, `current` the index of the one in use (-1 for none). A click says `picked(value)` and closes it.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Popover {
    id: choices
    property var items: []
    property int current: -1
    signal picked(string value)
    preferredWidth: Theme.size.menuTextWidth

    Repeater {
        model: choices.items
        ItemDelegate {
            required property var modelData
            required property int index
            objectName: "choice_" + modelData.value
            Layout.fillWidth: true
            text: modelData.text
            highlighted: index === choices.current
            icon.source: index === choices.current ? "image://icon/check" : ""
            onClicked: {
                choices.picked(modelData.value)
                choices.close()
            }
        }
    }
}
