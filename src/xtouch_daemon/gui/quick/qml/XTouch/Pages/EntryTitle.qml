// The title row of an inspector: what the entry is, and its id in a field (`idShown` false hides the field, for an entry
// without an id of its own). The items are named `<prefix>_title` and `<prefix>_id`.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

RowLayout {
    id: row
    property string prefix
    property string title
    property bool idShown: true
    property alias idText: idField.idText
    property alias reason: idField.reason
    property alias tip: idField.tip
    // the width of the field of the id
    readonly property real idWidth: 200
    signal renamed(string name)

    function focusId() { idField.focusAll() }

    spacing: Theme.space.m

    FadeText {
        objectName: row.prefix + "_title"
        text: row.title
        font.pointSize: Theme.fontSize.section
        font.bold: true
        color: Theme.colors.text
    }
    IdField {
        id: idField
        objectName: row.prefix + "_id"
        visible: row.idShown
        Layout.preferredWidth: row.idWidth
        Layout.maximumWidth: row.idWidth
        onRenamed: name => row.renamed(name)
    }
    Item { Layout.fillWidth: true }
}
