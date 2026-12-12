// The sections to show, in a narrow window where the toolbar has no room for their buttons: a switch for each, with the
// number of its rows.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Popover {
    id: sections
    required property QtObject mixer
    title: "Sections"
    preferredWidth: Theme.size.mixerDetailsField

    Repeater {
        model: sections.mixer.sections
        Switch {
            required property var modelData
            objectName: "section_switch_" + modelData.value
            visible: modelData.visible
            text: modelData.text + " (" + modelData.count + ")"
            checked: modelData.checked
            Layout.fillWidth: true
            onToggled: sections.mixer.toggleSection(modelData.value)
        }
    }
}
