// The 8 strips on their panel, as large as the space allows (the proportions stay). The strips are items painted with
// `QPainter`; where they sit comes from the `drawing` (a click picks a strip, a drag moves it, the others glide aside), what they show from the daemon. A click beside the strips picks nothing.
import QtQuick
import QtQuick.Controls
import QtQml
import XTouch
import XTouch.Controls
import XTouch.Device

Item {
    id: stage
    required property QtObject drawing
    property alias strips: strips

    objectName: "drawingStage"
    onWidthChanged: drawing.setSize(width, height)
    onHeightChanged: drawing.setSize(width, height)
    Component.onCompleted: drawing.setSize(width, height)

    PanelItem {
        anchors.fill: parent
        drawing: stage.drawing
        dark: Theme.dark
    }

    MouseArea {
        objectName: "drawingBackground"
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        onPressed: stage.drawing.clickBeside()
    }

    Repeater {
        id: strips
        model: stage.drawing.stripCount

        StripItem {
            id: strip
            required property int index
            objectName: "strip_" + index
            stripIndex: index
            drawing: stage.drawing
            dark: Theme.dark
            readonly property point place: stage.drawing.positions[index]
            x: stage.drawing.originX + place.x * stage.drawing.panelScale
            y: stage.drawing.originY + place.y * stage.drawing.panelScale
            width: stage.drawing.stripWidth
            height: stage.drawing.stripHeight
            z: stage.drawing.dragSource === index ? 1 : 0
            // the others make room for a dragged strip; everything else (a new size, the drop) happens at once
            readonly property bool gliding: stage.drawing.isDragging && stage.drawing.dragSource !== index
            Behavior on x { enabled: strip.gliding; ResizeAnimation {} }
            Behavior on y { enabled: strip.gliding; ResizeAnimation {} }
            Accessible.role: Accessible.Button
            Accessible.name: "Strip " + (index + 1)
            Accessible.description: description
            onContextRequested: (px, py) => {
                stripTip.close()
                menu.entries = stage.drawing.menuFor(index)
                menu.strip = index
                menu.popup(strip, px, py)
            }

            // the tooltip under the mouse, as a strip is tall: in Play each part has its own
            HoverHandler {
                id: pointer
            }
            ToolTip {
                id: stripTip
                objectName: "stripTip_" + strip.index
                text: strip.tip
                names: strip.name !== "" ? [strip.name] : []
                visible: strip.hovered && strip.tip !== "" && !stage.drawing.isDragging
                x: pointer.point.position.x - width / 2
                y: pointer.point.position.y + Theme.space.xl
            }
        }
    }

    // what can be done with a strip (`Drawing.menuFor`): a row per entry, as the drawing says
    Menu {
        id: menu
        objectName: "stripMenu"
        property int strip: 0
        property var entries: []
        Instantiator {
            model: menu.entries
            delegate: MenuItem {
                required property var modelData
                objectName: "stripMenu_" + modelData.id
                text: modelData.text
                description: modelData.description
                icon.source: "image://icon/" + modelData.icon
                enabled: modelData.enabled
                onTriggered: stage.drawing.moveStrip(menu.strip, modelData.target)
            }
            onObjectAdded: (index, object) => menu.insertItem(index, object)
            onObjectRemoved: (index, object) => menu.removeItem(object)
        }
    }
}
