// The preview of a startup or shutdown sequence: the 8 strips of the device side by side, playing the sequence over
// and over while it shows, and a button that plays it from the start. It knows nothing of forms: give it a `model` (a
// `SequencePreviewModel`, see `gui/quick/device/sequence.py`) and call `model.play(pace)` from Python.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls
import XTouch.Device

RowLayout {
    id: preview
    required property QtObject model
    property color cardColor: Theme.colors.raised
    property color edgeColor: Theme.colors.border

    objectName: "sequencePreview"
    spacing: Theme.space.xs

    // it plays only while it shows, in a window that is open
    Binding {
        when: preview.model !== null
        target: preview.model
        property: "playing"
        value: preview.visible && preview.Window.window !== null && preview.Window.window.visible
    }

    Row {
        objectName: "sequenceStrips"
        spacing: 1
        Accessible.role: Accessible.Graphic
        Accessible.name: "Preview of the sequence"
        Repeater {
            model: preview.model ? preview.model.stripModels : []
            PartItem {
                required property QtObject modelData
                model: modelData
                dark: Theme.dark
                cardColor: preview.cardColor
                edgeColor: preview.edgeColor
                cornerRadius: Theme.radius.small
                width: modelData.drawingWidth
                height: modelData.drawingHeight
            }
        }
    }

    IconButton {
        objectName: "sequenceReplay"
        Layout.alignment: Qt.AlignBottom
        iconName: "replay"
        tip: "Play it from the start"
        onClicked: if (preview.model) preview.model.replay()
    }
}
