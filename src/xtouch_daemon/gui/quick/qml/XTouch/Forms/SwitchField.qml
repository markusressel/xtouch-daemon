// An on/off option: the switch shows `shown` (the default while the option is not set); a click commits the other value.
// While the option is not set, a word beside it says so (`row.unsetText`: "default", or where it comes from): what
// applies then may change with a new version. Its reset button leaves it out again.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

FieldBase {
    id: field
    focusTarget: toggle
    readonly property bool unset: row.value === null && (row.unsetText ?? "") !== ""
    implicitHeight: toggle.implicitHeight
    implicitWidth: toggle.implicitWidth + (unset ? word.implicitWidth + Theme.space.s : 0)

    Switch {
        id: toggle
        objectName: "switch_" + field.spec.name
        onToggled: field.commit(checked)
    }
    Binding { target: toggle; property: "checked"; value: field.shown === true; restoreMode: Binding.RestoreNone }

    FadeText {
        id: word
        objectName: "switch_unset_" + field.spec.name
        visible: field.unset
        anchors { left: toggle.right; leftMargin: Theme.space.s; verticalCenter: toggle.verticalCenter }
        text: field.row.unsetText ?? ""
        color: Theme.colors.placeholder
    }
}
