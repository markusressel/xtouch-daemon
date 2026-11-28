// A row of buttons of which one is checked, like the field of a choice: a `SegmentGroup` made from a list. `items` is
// `[{value, text, checked, visible}]`: the one that is `checked` is on (none while another thing is picked elsewhere),
// one that is not `visible` grows away. A click says `picked(value)`; the checked one follows `items`, so the page
// decides. The button of a value is named `<objectName>_<value>` (`segment_<value>` without an `objectName`).
import QtQuick
import XTouch

SegmentGroup {
    id: segmented
    property var items: []
    signal picked(string value)

    Repeater {
        model: segmented.items
        SegmentButton {
            required property var modelData
            objectName: (segmented.objectName !== "" ? segmented.objectName + "_" : "segment_") + modelData.value
            text: modelData.text
            checked: modelData.checked === true
            shown: modelData.visible !== false
            onClicked: segmented.picked(modelData.value)
        }
    }
}
