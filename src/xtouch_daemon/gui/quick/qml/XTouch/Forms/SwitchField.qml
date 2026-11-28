// An on/off option: the switch shows `shown` (the default while the option is not set); a click commits the other value.
import QtQuick
import QtQuick.Controls
import XTouch

FieldBase {
    id: field
    focusTarget: toggle
    implicitHeight: toggle.implicitHeight
    implicitWidth: toggle.implicitWidth

    Switch {
        id: toggle
        objectName: "switch_" + field.spec.name
        onToggled: field.commit(checked)
    }
    Binding { target: toggle; property: "checked"; value: field.shown === true; restoreMode: Binding.RestoreNone }
}
